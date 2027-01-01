import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import tree_sitter_cpp
from tree_sitter import Language, Parser

from crest_knowledge_assistant.file_utils import (
    clear_generated_files,
    compute_artifact_checksum,
    get_file_paths,
)
from crest_knowledge_assistant.git_utils import get_git_state
from crest_knowledge_assistant.indexing.index_store import (
    INDEX_DIR,
    PROJECT_ROOT,
    IndexStore,
)
from crest_knowledge_assistant.models.extraction_version import ExtractionVersion
from crest_knowledge_assistant.models.semantic_entity import EntityKind, SemanticEntity

DATA_DIR = PROJECT_ROOT / "data"


# note that Parser is only an attribute, not a parent class
class LanguageParser:
    def __init__(self, language):
        self.parser = Parser(language)

    def parse(self, code):
        return self.parser.parse(code)


def first_child_of_type(node, node_type):
    for child in node.children:
        if child.type == node_type:
            return child
    return None


def find_by_field(node, field_name):
    results = []

    for i, child in enumerate(node.children):
        if node.field_name_for_child(i) == field_name:
            results.append(child)

        results.extend(find_by_field(child, field_name))

    return results


def is_namespace_or_file_scope(node):
    parent = node.parent

    while parent is not None:
        if parent.type in {
            "function_definition",
            "class_specifier",
            "struct_specifier",
            "lambda_expression",
        }:
            return False

        if parent.type == "translation_unit":
            return True

        parent = parent.parent

    return False


def contains_node_type(node, node_type):
    if node.type == node_type:
        return True

    return any(contains_node_type(child, node_type) for child in node.named_children)


def print_node(node):
    print("-----node description--------")
    print(f"Node type: {node.type}")
    print(node)
    print(f"Node start line: {node.start_point[0] + 1}")
    print(f"Node end line: {node.end_point[0] + 1}")
    print(f"Node text: {node.text.decode('utf-8')}")
    print("-----end of node description--------")


class EntityExtractor:
    def __init__(self, path: Path):
        self.path = path
        self.entities: list[SemanticEntity] = []
        self.namespace_stack: list[str] = []
        self.class_stack: list[str] = []
        self.struct_stack: list[str] = []
        self.store = IndexStore(
            entity_path=INDEX_DIR / f"{path.stem}{path.suffix}.jsonl"
        )

    def extract_namespace(self):
        """
        Extracts the current namespace from the namespace stack.
        """
        if self.namespace_stack:
            return "::".join(self.namespace_stack)
        return None

    def extract_namespace_parts(self, node) -> list[str]:
        """
        Extracts individual namespace components from a namespace
        name node.
        """
        if node is None:
            return ["<anonymous>"]

        if node.type == "namespace_identifier":
            return [node.text.decode("utf-8")]

        if node.type == "nested_namespace_specifier":
            parts = []

            for child in node.named_children:
                if child.type in {
                    "namespace_identifier",
                    "nested_namespace_specifier",
                }:
                    parts.extend(self.extract_namespace_parts(child))

            return parts

        raise ValueError(f"Unsupported namespace node type: {node.type}")

    def extract_name(self, node):
        """
        Extracts the name of a method from a qualified_identifier node.
        """
        if node.type == "qualified_identifier":
            name_node = node.child_by_field_name("name")
            if name_node.type == "qualified_identifier":
                return self.extract_name(name_node)
            elif name_node.type in {
                "identifier",
                "destructor_name",
                "operator_name",
            }:
                return name_node.text.decode()
        return None

    def extract_qualified_name(self, node):
        """
        Extracts the qualified name from a qualified_identifier node.
        """
        if node.type == "qualified_identifier":
            scope_node = node.child_by_field_name("scope")
            scope = (
                scope_node.text.decode()
                if scope_node.type == "namespace_identifier"
                else None
            )
            if scope:
                name_node = node.child_by_field_name("name")
                if name_node.type == "qualified_identifier":
                    return scope + "::" + self.extract_qualified_name(name_node)
                elif name_node.type in {
                    "identifier",
                    "destructor_name",
                    "operator_name",
                }:
                    return f"{scope}::{name_node.text.decode()}"
        return None

    def print_function_type(self, node):
        print("-----Function type-----")
        type_node = node.child_by_field_name("type")
        if type_node is not None:
            print(f"node type: {type_node.type}")
            if type_node.type == "primitive_type":
                print(f"Primitive Type: {type_node.text.decode()}")
            elif type_node.type == "type_identifier":
                print(f"Type Identifier: {type_node.text.decode()}")
            elif type_node.type == "struct_specifier":
                print(f"Struct Specifier: {type_node.text.decode()}")
            elif type_node.type == "qualified_identifier":
                namespace_identifier = type_node.child_by_field_name("scope")
                print(f"Namespace Identifier: {namespace_identifier.text.decode()}")
                type_identifier = type_node.child_by_field_name("name")
                print(f"Type Identifier: {type_identifier.text.decode()}")
            else:
                print(f"Unknown node type: {type_node.type}")
        else:
            print("This function does not have a type")

    def print_base_class(self, node):
        base_class_clause_node = first_child_of_type(node, "base_class_clause")
        if base_class_clause_node is not None:
            access_specifier_node = first_child_of_type(
                base_class_clause_node, "access_specifier"
            )
            if access_specifier_node.type == "access_specifier":
                print(
                    f"access_specifier_node text: {access_specifier_node.text.decode('utf-8')}"
                )
            type_identifier_node = first_child_of_type(
                base_class_clause_node, "type_identifier"
            )

            if type_identifier_node.type == "type_identifier":
                print(
                    f"type_identifier_node text: {type_identifier_node.text.decode('utf-8')}"
                )
        else:
            print("This class does not inherit from a base class")

    def process_node(self, node, path):

        # print_node(node)

        if node.type == "function_definition":
            entity = self.process_function_node(node, path)
            print(f"Entity: {entity}")
            return entity

        elif node.type == "enum_specifier":
            entity = self.process_enum_node(node, path)
            print(f"Entity: {entity}")
            return entity

        elif node.type == "struct_specifier":
            entity = self.process_struct_node(node, path)
            print(f"Entity: {entity}")
            return entity

        elif node.type == "class_specifier":
            entity = self.process_class_node(node, path)
            print(f"Entity: {entity}")
            return entity

        elif node.type == "expression_statement":
            entity = self.process_expression_node(node, path)
            print(f"Entity: {entity}")
            return entity

        elif node.type == "declaration" and is_namespace_or_file_scope(node):
            entity = self.process_declaration_node(node, path)
            print(f"Entity: {entity}")
            return entity

        return None

    # Handles distinct C++ declarator forms in one place.
    def process_function_node(self, node, path):  # noqa: C901

        source_bytes = path.read_bytes()

        if node.type == "function_definition":
            self.print_function_type(node)
            identifier_node = None
            test_macro = None
            test_suite = None
            declarator_node = node.child_by_field_name("declarator")
            if declarator_node.type == "function_declarator":
                identifier_node = declarator_node.child_by_field_name("declarator")
            elif declarator_node.type in {"reference_declarator", "pointer_declarator"}:
                function_declarator_node = first_child_of_type(
                    declarator_node, "function_declarator"
                )
                identifier_node = function_declarator_node.child_by_field_name(
                    "declarator"
                )

            if identifier_node.type == "qualified_identifier":  # class method
                kind = EntityKind.METHOD
                name = self.extract_name(identifier_node)
                parts = []
                parts.extend(self.namespace_stack)
                qualified_name = self.extract_qualified_name(identifier_node)
                if qualified_name:
                    parts.append(qualified_name)
                fully_qualified_name = "::".join(parts)
                print(f"Fully qualified name: {fully_qualified_name}")

            elif (
                identifier_node.type == "identifier"
            ):  # free functions, test macros and inline constructors
                if len(self.class_stack) > 0 or len(self.struct_stack) > 0:
                    kind = EntityKind.METHOD
                else:
                    kind = EntityKind.FUNCTION
                name = identifier_node.text.decode()
                parameter_types = []
                if name.lstrip().startswith("TEST"):
                    kind = EntityKind.TEST
                    test_macro = name
                    parameter_list = declarator_node.child_by_field_name("parameters")
                    for parameter in parameter_list.named_children:
                        if parameter.type == "parameter_declaration":
                            type_node = parameter.child_by_field_name("type")
                            if type_node is not None:
                                parameter_types.append(type_node.text.decode())
                    print(f"Test parameters: {parameter_types}")
                    name = parameter_types[1]
                    test_suite = parameter_types[0]

                parts = []
                parts.extend(self.namespace_stack)
                parts.extend(self.class_stack)
                parts.extend(self.struct_stack)
                if len(parameter_types) > 0:
                    parts.extend(parameter_types[0:1])
                if name:
                    parts.append(name)
                fully_qualified_name = "::".join(parts)
                print(f"Fully qualified name: {fully_qualified_name}")

            elif (
                identifier_node.type == "field_identifier"
            ):  # field or method member of a class/struct or union
                kind = EntityKind.METHOD
                name = identifier_node.text.decode()
                parts = []
                parts.extend(self.namespace_stack)
                parts.extend(self.class_stack)
                parts.extend(self.struct_stack)
                if name:
                    parts.append(name)
                fully_qualified_name = "::".join(parts)
                print(f"Fully qualified name: {fully_qualified_name}")

            # operator overload and inline destructor
            elif identifier_node.type in {"operator_name", "destructor_name"}:
                if len(self.class_stack) > 0 or len(self.struct_stack) > 0:
                    kind = EntityKind.METHOD
                else:
                    kind = EntityKind.FUNCTION
                name = identifier_node.text.decode()
                parts = []
                parts.extend(self.namespace_stack)
                parts.extend(self.class_stack)
                parts.extend(self.struct_stack)
                if name:
                    parts.append(name)
                fully_qualified_name = "::".join(parts)
                print(f"Fully qualified name: {fully_qualified_name}")

            end = node.child_by_field_name("body") or next(
                (
                    child
                    for child in node.children
                    if child.type
                    in {
                        "default_method_clause",
                        "delete_method_clause",
                    }
                ),
                None,
            )
            # unique identifier
            relative_source_file = path.relative_to(DATA_DIR)
            id = hashlib.sha256(
                relative_source_file.as_posix().encode("utf-8")
                + b"\0"
                + fully_qualified_name.encode("utf-8")
                + b"\0"
                + source_bytes[node.start_byte : end.start_byte]
            ).hexdigest()
            signature = source_bytes[node.start_byte : end.start_byte].decode("utf-8")
            entity = SemanticEntity(
                id=id,
                kind=EntityKind.TEST if signature.lstrip().startswith("TEST") else kind,
                name=name,
                qualified_name=fully_qualified_name,
                namespace=self.extract_namespace(),
                source_file=path.relative_to(PROJECT_ROOT),
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=signature,
                documentation=None,
                source_code=node.text.decode("utf-8"),
                test_macro=test_macro,
                test_suite=test_suite,
            )
            return entity

        return None

    def process_class_node(self, node, path):

        source_bytes = path.read_bytes()
        body = node.child_by_field_name("body")

        if node.type == "class_specifier":
            name_node = node.child_by_field_name("name")
            name = (
                name_node.text.decode("utf-8")
                if name_node.type == "type_identifier"
                else None
            )
            print(f"Class name: {name}")
            print(f"Namespace stack: {self.namespace_stack}")
            print(f"Class stack: {self.class_stack}")
            # self.print_base_class(node) # identify the base class if any
            parts = []
            parts.extend(self.namespace_stack)
            parts.extend(self.class_stack)
            if name:
                parts.append(name)
            fully_qualified_name = "::".join(parts)
            print(f"Fully qualified class name: {fully_qualified_name}")

            # unique identifier
            relative_source_file = path.relative_to(DATA_DIR)
            id = hashlib.sha256(
                relative_source_file.as_posix().encode("utf-8")
                + b"\0"
                + fully_qualified_name.encode("utf-8")
                + b"\0"
                + source_bytes[node.start_byte : body.start_byte]
            ).hexdigest()

            entity = SemanticEntity(
                id=id,
                kind=EntityKind.CLASS,
                name=name,
                qualified_name=fully_qualified_name,
                namespace=self.extract_namespace(),
                source_file=path.relative_to(PROJECT_ROOT),
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=source_bytes[node.start_byte : body.start_byte].decode(
                    "utf-8"
                ),
                documentation=None,
                source_code=node.text.decode("utf-8"),
            )
            return entity

        return None

    def process_struct_node(self, node, path):

        source_bytes = path.read_bytes()
        body = node.child_by_field_name("body")

        if node.type == "struct_specifier":
            name_node = node.child_by_field_name("name")
            name = (
                name_node.text.decode("utf-8")
                if name_node.type == "type_identifier"
                else None
            )
            print(f"Struct name: {name}")
            parts = []
            parts.extend(self.namespace_stack)
            parts.extend(self.class_stack)
            if name:
                parts.append(name)
            fully_qualified_name = "::".join(parts)
            print(f"Fully qualified struct name: {fully_qualified_name}")

            # unique identifier
            relative_source_file = path.relative_to(DATA_DIR)
            id = hashlib.sha256(
                relative_source_file.as_posix().encode("utf-8")
                + b"\0"
                + fully_qualified_name.encode("utf-8")
                + b"\0"
                + source_bytes[node.start_byte : body.start_byte]
            ).hexdigest()

            entity = SemanticEntity(
                id=id,
                kind=EntityKind.STRUCT,
                name=name,
                qualified_name=fully_qualified_name,
                namespace=self.extract_namespace(),
                source_file=path.relative_to(PROJECT_ROOT),
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=source_bytes[node.start_byte : body.start_byte].decode(
                    "utf-8"
                ),
                documentation=None,
                source_code=node.text.decode("utf-8"),
            )
            return entity

        return None

    def process_enum_node(self, node, path):

        source_bytes = path.read_bytes()
        body = node.child_by_field_name("body")

        if node.type == "enum_specifier":
            name_node = node.child_by_field_name("name")
            name = (
                name_node.text.decode("utf-8")
                if name_node.type == "type_identifier"
                else None
            )
            print(f"Enum name: {name}")
            parts = []
            parts.extend(self.namespace_stack)
            parts.extend(self.class_stack)
            if name:
                parts.append(name)
            fully_qualified_name = "::".join(parts)
            print(f"Fully qualified enum name: {fully_qualified_name}")

            # unique identifier
            relative_source_file = path.relative_to(DATA_DIR)
            id = hashlib.sha256(
                relative_source_file.as_posix().encode("utf-8")
                + b"\0"
                + fully_qualified_name.encode("utf-8")
                + b"\0"
                + source_bytes[node.start_byte : body.start_byte]
            ).hexdigest()

            entity = SemanticEntity(
                id=id,
                kind=EntityKind.ENUM,
                name=name,
                qualified_name=fully_qualified_name,
                namespace=self.extract_namespace(),
                source_file=path.relative_to(PROJECT_ROOT),
                start_line=node.start_point[0] + 1,
                end_line=node.end_point[0] + 1,
                signature=source_bytes[node.start_byte : body.start_byte].decode(
                    "utf-8"
                ),
                documentation=None,
                source_code=node.text.decode("utf-8"),
            )
            return entity

        return None

    def process_expression_node(self, node, path: Path):

        source_bytes = path.read_bytes()

        if node.type == "expression_statement":
            call_expression_node = first_child_of_type(node, "call_expression")
            if call_expression_node:
                identifier_node = call_expression_node.child_by_field_name("function")
                argument_list_node = call_expression_node.child_by_field_name(
                    "arguments"
                )
                if (
                    identifier_node.text.decode("utf-8")
                    .lstrip()
                    .startswith("INSTANTIATE_TEST_SUITE_P")
                ):
                    kind = EntityKind.TEST_INSTANTIATION
                    test_macro: str = identifier_node.text.decode("utf-8")
                    args = argument_list_node.named_children
                    if (
                        len(args) >= 3
                        and args[0].type == "identifier"
                        and args[1].type == "identifier"
                        and args[2].type == "call_expression"
                    ):
                        instance_name = args[0].text.decode("utf-8")
                        test_suite = args[1].text.decode("utf-8")
                        test_parameter_expression = args[2].text.decode("utf-8")
                    if instance_name and test_suite and test_parameter_expression:
                        name = instance_name
                        parts = []
                        parts.extend(self.namespace_stack)
                        parts.extend(self.class_stack)
                        parts.extend([test_suite])
                        parts.append(name)
                        fully_qualified_name = "::".join(parts)
                        print(f"Fully qualified enum name: {fully_qualified_name}")

                        # unique identifier
                        relative_source_file = path.relative_to(DATA_DIR)
                        id = hashlib.sha256(
                            relative_source_file.as_posix().encode("utf-8")
                            + b"\0"
                            + fully_qualified_name.encode("utf-8")
                            + b"\0"
                            + source_bytes[
                                node.start_byte : call_expression_node.end_byte
                            ]
                        ).hexdigest()

                        entity = SemanticEntity(
                            id=id,
                            kind=kind,
                            name=name,
                            qualified_name=fully_qualified_name,
                            namespace=self.extract_namespace(),
                            source_file=path.relative_to(PROJECT_ROOT),
                            start_line=node.start_point[0] + 1,
                            end_line=node.end_point[0] + 1,
                            signature=source_bytes[
                                node.start_byte : call_expression_node.end_byte
                            ].decode("utf-8"),
                            documentation=None,
                            source_code=node.text.decode("utf-8"),
                            test_macro=test_macro,
                            test_suite=test_suite,
                            test_parameter_expression=test_parameter_expression,
                        )
                        return entity

        return None

    def process_declaration_node(self, node, path: Path):

        source_bytes = path.read_bytes()

        if node.type == "declaration" and not contains_node_type(
            node, "function_declarator"
        ):
            type_qualifier_node = first_child_of_type(node, "type_qualifier")
            if type_qualifier_node:
                type = type_qualifier_node.text.decode("utf-8")
                if type == "const" or type == "constexpr":
                    init_declarator_node = node.child_by_field_name("declarator")
                    if init_declarator_node:
                        identifier_node = init_declarator_node.child_by_field_name(
                            "declarator"
                        )
                        value_node = init_declarator_node.child_by_field_name("value")
                        if identifier_node and identifier_node.type == "identifier":
                            name = identifier_node.text.decode("utf-8")
                            print(f"Constant name: {name}")
                        if value_node:
                            constant_value = value_node.text.decode("utf-8")
                            print(f"Constant value: {constant_value}")
                        if name and constant_value:
                            kind = EntityKind.CONSTANT
                            parts = []
                            parts.extend(self.namespace_stack)
                            parts.extend(self.class_stack)
                            parts.append(name)
                            fully_qualified_name = "::".join(parts)
                            print(f"Fully qualified enum name: {fully_qualified_name}")

                            # unique identifier
                            relative_source_file = path.relative_to(DATA_DIR)
                            id = hashlib.sha256(
                                relative_source_file.as_posix().encode("utf-8")
                                + b"\0"
                                + fully_qualified_name.encode("utf-8")
                                + b"\0"
                                + source_bytes[
                                    node.start_byte : identifier_node.end_byte
                                ]
                            ).hexdigest()

                            entity = SemanticEntity(
                                id=id,
                                kind=kind,
                                name=name,
                                qualified_name=fully_qualified_name,
                                namespace=self.extract_namespace(),
                                source_file=path.relative_to(PROJECT_ROOT),
                                start_line=node.start_point[0] + 1,
                                end_line=node.end_point[0] + 1,
                                signature=source_bytes[
                                    node.start_byte : identifier_node.end_byte
                                ].decode("utf-8"),
                                documentation=None,
                                source_code=node.text.decode("utf-8"),
                                constant_value=constant_value,
                            )
                            return entity

        return None

    def walk(self, node, level=0):  # noqa: C901

        entity = None
        print("##############################")
        print(f"Processing node at level {level}")
        print("  " * level + node.type)
        print_node(node)

        if node.type == "namespace_definition":
            name_node = node.child_by_field_name("name")

            namespace_parts = self.extract_namespace_parts(name_node)

            print(f"Namespace parts: {namespace_parts}")

            self.namespace_stack.extend(namespace_parts)

            try:
                for child in node.children:
                    self.walk(child, level=level + 1)
            finally:
                for _ in namespace_parts:
                    self.namespace_stack.pop()

            print("  " * level + f"Exiting namespace: {'::'.join(namespace_parts)}")

            return

        if node.type == "class_specifier":
            name_node = node.child_by_field_name("name")
            name = (
                name_node.text.decode("utf-8")
                if name_node.type == "type_identifier"
                else None
            )
            if name:
                print(f"Class name: {name}")
                entity = self.process_node(node, self.path)
                if entity is not None:
                    self.entities.append(entity)
                self.class_stack.append(name)

                for child in node.children:
                    self.walk(child, level=level + 1)

                print("  " * level + f"Exiting class: {name}")
                self.class_stack.pop()
                return

        if node.type == "struct_specifier":
            body = node.child_by_field_name("body")
            if body is None:
                # This is just a struct used as a type.
                return

            name_node = node.child_by_field_name("name")
            name = (
                name_node.text.decode("utf-8")
                if name_node.type == "type_identifier"
                else None
            )
            if name:
                print(f"Struct name: {name}")
                entity = self.process_node(node, self.path)
                if entity is not None:
                    self.entities.append(entity)
                self.struct_stack.append(name)

                for child in node.children:
                    self.walk(child, level=level + 1)

                print("  " * level + f"Exiting struct: {name}")
                self.struct_stack.pop()
                return

        entity = self.process_node(node, self.path)
        if entity is not None:
            self.entities.append(entity)

        for child in node.children:
            self.walk(child, level=level + 1)


def main():

    source_git_reference, source_git_dirty = get_git_state(DATA_DIR / "CrestApi")

    extractor_git_reference, extractor_git_dirty = get_git_state(
        PROJECT_ROOT,
        ignore_submodules=True,
    )

    file_paths: list[Path] = [
        file_path
        for file_path in get_file_paths(DATA_DIR / "CrestApi")
        if file_path.suffix in {".cxx", ".h"}
    ]

    if not file_paths:
        raise RuntimeError("No CREST source files found.")

    print(file_paths)

    language = Language(tree_sitter_cpp.language())
    parser = LanguageParser(language)

    # Invalidate the previous extraction.
    store = IndexStore()
    store.invalidate_extraction_version()

    # Remove previously generated artifacts.
    clear_generated_files(
        INDEX_DIR,
        pattern="*.jsonl",
    )

    entity_count = 0

    for path in file_paths:
        print(f"Processing file: {path}")
        tree = parser.parse(path.read_bytes())
        print(tree.root_node.type)

        extractor = EntityExtractor(path)
        extractor.walk(tree.root_node)

        entity_count += len(extractor.entities)
        extractor.store.save_entities(extractor.entities)

    print(f"Total entities extracted: {entity_count}")

    entities_collection_sha256 = compute_artifact_checksum(
        INDEX_DIR.rglob("*.jsonl"),
        base_dir=INDEX_DIR,
    )

    extraction_version = ExtractionVersion(
        extraction_id=str(uuid4()),
        source_git_reference=source_git_reference,
        extractor_git_reference=extractor_git_reference,
        extraction_date=datetime.now(UTC).isoformat(),
        entity_count=entity_count,
        source_git_dirty=source_git_dirty,
        extractor_git_dirty=extractor_git_dirty,
        entities_collection_sha256=entities_collection_sha256,
    )

    store.save_extraction_version(extraction_version)


if __name__ == "__main__":
    main()
