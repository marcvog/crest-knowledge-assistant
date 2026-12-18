"""Minimal Streamlit chat UI for the CREST Knowledge Assistant.

Run from the project root with:
    streamlit run path/to/crest_streamlit_app.py
"""

import hmac
import os
import re
import uuid

import streamlit as st
from dotenv import load_dotenv
from langfuse import get_client, propagate_attributes

from crest_knowledge_assistant.rag.rag_pipeline import RAGPipeline
from crest_knowledge_assistant.structural.query_router import QueryRouter
from crest_knowledge_assistant.structural.structural_pipeline import StructPipeline

load_dotenv()  # Load environment variables from .env file
langfuse = get_client()

APP_ENVIRONMENT = os.getenv("APP_ENVIRONMENT", "development")


def check_password() -> None:
    expected_password = os.getenv("APP_PASSWORD")

    if not expected_password:
        raise RuntimeError("APP_PASSWORD is not configured")

    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if st.session_state.authenticated:
        return

    password = st.text_input(
        "Password",
        type="password",
    )

    if not password:
        st.stop()

    if hmac.compare_digest(password, expected_password):
        st.session_state.authenticated = True
        st.rerun()

    st.error("Incorrect password")
    st.stop()


check_password()

MAX_HISTORY_TURNS = 3


def clean_history_message(text: str) -> str:
    return re.sub(r"\[\d+\]", "", text).strip()


def submit_feedback(
    message: dict,
    widget_key: str,
) -> None:
    feedback = st.session_state[widget_key]

    if feedback is None or message["feedback"] is not None:
        return

    trace_id = message.get("trace_id")

    if not trace_id:
        return

    langfuse.create_score(
        trace_id=trace_id,
        name="user-feedback",
        value=feedback,
        data_type="BOOLEAN",
        comment="Feedback submitted through the Streamlit UI",
    )

    message["feedback"] = feedback


def render_feedback(message: dict) -> None:
    trace_id = message.get("trace_id")

    if not trace_id:
        return

    widget_key = f"feedback_{trace_id}"

    st.feedback(
        "thumbs",
        key=widget_key,
        disabled=message["feedback"] is not None,
        on_change=submit_feedback,
        args=(message, widget_key),
    )

    if message["feedback"] is not None:
        st.caption("Thank you for your feedback.")


def render_assistant_message(message: dict) -> None:
    st.markdown(message["content"])

    if "actual_route" in message:
        st.caption(f"Route: {message['actual_route']}")

    if "hits" in message:
        with st.expander("Retrieved documents"):
            for i, hit in enumerate(message["hits"], start=1):
                st.markdown(
                    f"**{i}. {hit.metadata['qualified_name']}** "
                    f"— similarity `{hit.score:.4f}`"
                )

    render_feedback(message)


st.set_page_config(
    page_title="CREST Knowledge Assistant",
    page_icon="💬",
)


@st.cache_resource
def get_rag_pipeline() -> RAGPipeline:
    """Create the RAG pipeline once and reuse it across Streamlit reruns."""
    return RAGPipeline()


@st.cache_resource
def get_struct_pipeline() -> StructPipeline:
    """Create the structural pipeline once and reuse it across Streamlit reruns."""
    return StructPipeline()


@st.cache_resource
def get_query_router() -> QueryRouter:
    """Create the query router once and reuse it across Streamlit reruns."""
    return QueryRouter()


if "messages" not in st.session_state:
    st.session_state.messages = []

if "rag_history" not in st.session_state:
    st.session_state.rag_history = []

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

st.title("CREST Knowledge Assistant")
st.caption("Ask questions about the CREST software project.")

with st.sidebar:
    st.header("Settings")
    top_k = st.slider(
        "Retrieved chunks",
        min_value=1,
        max_value=10,
        value=5,
        help="How many relevant code chunks to give to the language model.",
    )

    st.container(height="stretch")

    if st.button("Log out", width="stretch"):
        st.session_state.authenticated = False
        st.rerun()

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        if message["role"] == "assistant":
            render_assistant_message(message)
        else:
            st.markdown(message["content"])

if question := st.chat_input("Ask a question about CREST..."):
    st.session_state.messages.append({"role": "user", "content": question})

    with st.chat_message("user"):
        st.markdown(question)

    with (
        st.chat_message("assistant"),
        st.spinner("Searching CREST and preparing an answer..."),
    ):
        try:
            with (
                langfuse.start_as_current_observation(
                    as_type="span",
                    name="crest-query",
                    input={"question": question},
                ) as trace,
                propagate_attributes(
                    session_id=st.session_state.session_id,
                    metadata={
                        "app_environment": APP_ENVIRONMENT,
                        "configured_top_k": str(top_k),
                        "max_history_turns": str(MAX_HISTORY_TURNS),
                    },
                ),
            ):
                trace_id = langfuse.get_current_trace_id()

                with langfuse.start_as_current_observation(
                    as_type="span",
                    name="query-routing",
                    input={"question": question},
                ) as routing_span:
                    routed_query = get_query_router().route(question)

                    routing_span.update(
                        output={"selected_pipeline": routed_query.pipeline},
                    )

                actual_route = routed_query.pipeline

                if routed_query.pipeline == "structural":
                    structural_query = routed_query.structural_query

                    if structural_query is None:
                        raise ValueError(
                            "Structural route selected without a structural query"
                        )

                    answer, hits = get_struct_pipeline().answer(structural_query)

                    if not hits:
                        actual_route = "semantic"
                        answer, hits = get_rag_pipeline().answer(
                            question,
                            top_k=top_k,
                            history=st.session_state.rag_history[
                                -2 * MAX_HISTORY_TURNS :
                            ],
                        )
                else:
                    answer, hits = get_rag_pipeline().answer(
                        question,
                        top_k=top_k,
                        history=st.session_state.rag_history[-2 * MAX_HISTORY_TURNS :],
                    )

                trace.update(
                    output={
                        "answer": answer,
                        "actual_route": actual_route,
                    },
                    metadata={
                        "selected_route": routed_query.pipeline,
                        "actual_route": actual_route,
                        "fallback_used": routed_query.pipeline != actual_route,
                        "hit_count": len(hits),
                    },
                )

        except Exception as exc:
            st.error(f"The assistant could not answer: {exc}")

        else:
            st.session_state.last_hits = hits

            assistant_message = {
                "role": "assistant",
                "content": answer,
                "trace_id": trace_id,
                "feedback": None,
                "actual_route": actual_route,
                "hits": hits,
            }

            st.session_state.messages.append(assistant_message)

            if actual_route == "semantic":
                st.session_state.rag_history.extend(
                    [
                        {"role": "user", "content": question},
                        {
                            "role": "assistant",
                            "content": clean_history_message(answer),
                        },
                    ]
                )

            render_assistant_message(assistant_message)
