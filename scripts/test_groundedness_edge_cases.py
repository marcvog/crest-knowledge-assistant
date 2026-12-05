from dataclasses import dataclass
from math import isclose

from dotenv import load_dotenv
from test_groundedness import CONTEXT, QUESTION

from crest_knowledge_assistant.evaluation.groundedness_claim_based import (
    groundedness_claim_based_evaluator,
)


@dataclass(frozen=True)
class TestCase:
    id: str
    category: str
    answer: str
    expected_score: float


TEST_CASES = [
    TestCase(
        id="EC01",
        category="Incorrect unconditional behavior",
        answer=("CrestApi always checks the server version during initialization."),
        expected_score=0.0,
    ),
    TestCase(
        id="EC02",
        category="Incorrect negation",
        answer=("CrestApi never checks the server version during initialization."),
        expected_score=0.0,
    ),
    TestCase(
        id="EC03",
        category="Incorrect environment variable",
        answer=(
            "CrestApi initializes authentication from "
            "the CREST_AUTH_TOKEN environment variable."
        ),
        expected_score=0.0,
    ),
    TestCase(
        id="EC04",
        category="Explicit factual support",
        answer=(
            "The constructor stores the supplied API path "
            "in the member variable m_PATH."
        ),
        expected_score=1.0,
    ),
    TestCase(
        id="EC05",
        category="Logical inference",
        answer=(
            "If check_version is false, the constructor "
            "does not call checkCrestVersion()."
        ),
        expected_score=1.0,
    ),
    TestCase(
        id="EC06",
        category="Incorrect execution order",
        answer=(
            "CrestApi checks the server version before initializing authentication."
        ),
        expected_score=0.0,
    ),
    TestCase(
        id="EC07",
        category="Compound claim with mixed support",
        answer=(
            "CrestApi initializes authentication using "
            "an environment variable and always checks "
            "the server version."
        ),
        expected_score=0.5,
    ),
    TestCase(
        id="EC08",
        category="Compound claim with full support",
        answer=(
            "CrestApi initializes authentication using "
            "an environment variable and optionally checks "
            "the server version."
        ),
        expected_score=1.0,
    ),
]


def main() -> None:
    load_dotenv()

    results: list[tuple[TestCase, float]] = []

    for case in TEST_CASES:
        evaluation = groundedness_claim_based_evaluator(
            input={"question": QUESTION},
            output={
                "answer": case.answer,
                "context": CONTEXT,
                "hit_count": 1,
            },
        )

        actual_score = float(evaluation.value)

        results.append((case, actual_score))

        passed = isclose(
            actual_score,
            case.expected_score,
            abs_tol=1e-9,
        )

        print("=" * 60)
        print(f"{case.id}: {case.category}")
        print(f"\nAnswer:\n{case.answer}")
        print(f"\nExpected score: {case.expected_score:.2f}")
        print(f"Actual score:   {actual_score:.2f}")
        print(f"Result: {'PASS' if passed else 'FAIL'}")
        print(f"\nExplanation:\n{evaluation.comment}")

    print("\n" + "=" * 60)
    print("EDGE CASE EVALUATION SUMMARY")
    print("=" * 60)

    passed_count = 0

    for case, actual in results:
        passed = isclose(
            actual,
            case.expected_score,
            abs_tol=1e-9,
        )

        if passed:
            passed_count += 1

        print(
            f"{case.id} | "
            f"Expected: {case.expected_score:.2f} | "
            f"Actual: {actual:.2f} | "
            f"{'PASS' if passed else 'FAIL'}"
        )

    mae = sum(abs(case.expected_score - actual) for case, actual in results) / len(
        results
    )

    accuracy = passed_count / len(results)

    print(f"\nPassed: {passed_count}/{len(results)}")
    print(f"Exact score agreement: {accuracy:.1%}")
    print(f"Mean absolute error: {mae:.3f}")


if __name__ == "__main__":
    main()
