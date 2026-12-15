# Coding Standards

1.1 All public functions must have type hints and a one-line docstring.
1.2 Every pull request must include tests for new or changed behavior.
2.1 All outbound calls must use exponential backoff with jitter and at most 5 attempts.
2.2 Never log secrets or tokens.
