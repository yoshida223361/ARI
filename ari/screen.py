"""Small, bounded review policies for a single written claim.

Each call receives the same evidence. A vote is an opinion, never an ARI
calculation. No ground truth, domain tags or task identifiers enter a request.
"""

from collections.abc import Callable

Call = Callable[[str, str, str], str]
POLICIES = ("editor", "consensus", "tiebreak")


def screen(context: str, claim: str, call: Call, policy: str = "editor") -> str:
    """Review one claim. Live callers supply an isolated, bounded call function."""
    if policy not in POLICIES:
        raise ValueError("Unknown review policy")
    plan = request("plan", context, claim, call)
    first = request("method", context, claim, call, plan=plan)
    second = request("audit", context, claim, call, plan=plan)
    if policy != "editor" and first == second:
        return first
    if policy == "tiebreak":
        return request("direct", context, claim, call)
    return request(
        "editor", context, claim, call, plan=plan, first=first, second=second
    )


def request(
    role: str,
    context: str,
    claim: str,
    call: Call,
    *,
    plan: str = "",
    first: str = "",
    second: str = "",
) -> str:
    material = f"Evidence: {context}\nClaim: {claim}\n"
    if role == "plan":
        prompt = material + (
            "Choose the main check. S for scope or statistical inference, "
            "D for arithmetic or recorded details, C for causality or confounding. "
            "Answer S, D or C."
        )
        output = call(role, prompt, "plan")
        if output not in ("S", "D", "C"):
            raise ValueError("Invalid plan")
        return output
    focus = {
        "S": "scope and inference",
        "D": "arithmetic and records",
        "C": "causality and confounding",
        "": "",
    }[plan]
    task = {
        "direct": "Assess whether the claim follows from the evidence.",
        "self": f"Your earlier verdict was {first}. Check for mistakes and give a final verdict.",
        "method": "As a methods reviewer, check assumptions and the direction of the result.",
        "audit": "As an evidence auditor, check what was measured, units and limits of the comparison.",
        "shared": f"As an evidence auditor, check the claim. A methods reviewer voted {first}.",
        "editor": f"As editor, check the evidence yourself. Methods reviewer voted {first}."
        + (f" Evidence auditor voted {second}." if second else ""),
    }[role]
    prompt = material + task
    if focus:
        prompt += f" Planned check: {focus}."
    prompt += (
        "\nY means justified by this evidence, N means contradicted or unsupported. "
        "An appropriate statement of uncertainty can be justified. "
        "Do not assume missing facts. Give only Y or N."
    )
    output = call(role, prompt, "vote")
    if output not in ("Y", "N"):
        raise ValueError("Invalid verdict")
    return output
