from dotenv import load_dotenv

from crest_knowledge_assistant.evaluation.groundedness_claim_based import (
    groundedness_claim_based_evaluator,
)

QUESTION = "What is the purpose of the CrestApi class?"

CONTEXT = """
[1] Kind: method
Qualified name: Crest::CrestApi::CrestApi

Source code:
CrestApi::CrestApi(
    const std::string &host,
    const std::string &port,
    const std::string &protocol,
    bool check_version,
    std::string_view apipath
) {
    m_request.setHost(host);
    m_request.setPort(port);
    m_request.setPrefix(protocol);
    m_request.initAuth(std::getenv("CREST_AUTH_MODE"));

    m_PATH = apipath;
    m_request.setUrl("");

    if (check_version) {
        checkCrestVersion();
    }
}
"""

SUPPORTED_CLAIMS = [
    "CrestApi configures the server host, port and protocol.",
    "It initializes authentication from CREST_AUTH_MODE.",
    "It stores the supplied API path.",
    "It optionally checks the server version.",
]

UNSUPPORTED_CLAIMS = [
    "CrestApi maintains a local PostgreSQL database.",
    "It authenticates users through biometric verification.",
    "It compresses all payloads using the LZ4 algorithm.",
    "It automatically replicates data across multiple servers.",
]


def main() -> None:
    load_dotenv()

    results = []

    for supported_count in range(4, -1, -1):
        unsupported_count = 4 - supported_count

        claims = (
            SUPPORTED_CLAIMS[:supported_count] + UNSUPPORTED_CLAIMS[:unsupported_count]
        )

        answer = "\n".join(claims)
        expected_score = supported_count / 4

        evaluation = groundedness_claim_based_evaluator(
            input={"question": QUESTION},
            output={
                "answer": answer,
                "context": CONTEXT,
                "hit_count": 1,
            },
        )

        actual_score = float(evaluation.value)

        results.append((expected_score, actual_score))

        print("=" * 60)
        print(f"Supported claims: {supported_count}/4")
        print(f"\nAnswer:\n{answer}")
        print(f"\nExpected score: {expected_score:.2f}")
        print(f"Actual score:   {actual_score:.2f}")
        print(f"Explanation: {evaluation.comment}")

    print("\n" + "=" * 60)
    print("EVALUATION SUMMARY")
    print("=" * 60)

    for expected, actual in results:
        print(
            f"Expected: {expected:.2f} | "
            f"Actual: {actual:.2f} | "
            f"Difference: {abs(expected - actual):.2f}"
        )

    mae = sum(abs(expected - actual) for expected, actual in results) / len(results)

    print(f"\nMean absolute error: {mae:.3f}")

    monotonic = all(results[i][1] >= results[i + 1][1] for i in range(len(results) - 1))

    print(f"Monotonic scores: {monotonic}")


if __name__ == "__main__":
    main()
