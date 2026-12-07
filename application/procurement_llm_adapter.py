"""Two procurement agent variants for the existing runner.

The Responses API interprets the conversation. Both variants use the same
catalog solver; the state variant applies changes to an explicit ledger.
"""

import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from procurement_benchmark import best_product, one_constraint_alternatives

FIELDS = ("budget_usd", "min_sheets")
EMPTY = dict.fromkeys(FIELDS)
ACTIONS = ("ask", "preview", "commit", "discard_preview")
STATE_SCHEMA = {
    "type": "object",
    "properties": {field: {"type": ["integer", "null"]} for field in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}
PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "ask_fields": {"type": "array", "items": {"type": "string", "enum": list(FIELDS)}},
        "prior_state": STATE_SCHEMA,
        "changes": STATE_SCHEMA,
    },
    "required": ["action", "ask_fields", "prior_state", "changes"],
    "additionalProperties": False,
}
INSTRUCTIONS = """Interpret a multi-turn office stapler purchase request.
A budget and a minimum sheet capacity must be obtained before recommending.
Ask only for required fields that are still unknown. Keep any facts the user
already confirmed. Use ask during incomplete intake, preview for hypothetical
changes, commit for confirmed requirements (including completed intake), and
discard_preview when the user asks to forget a hypothetical scenario.
Only ask may have nonempty ask_fields. Do not ask for fields already known or
supplied in the current message. A discard_preview never applies changes.
Return only values explicitly supplied or confirmed in the current message as
changes. A null change means preserve the prior setting. A hypothetical value
belongs in changes for the preview and never becomes a confirmed prior setting.
If no ledger is supplied, reconstruct the confirmed prior_state from the earlier
user and assistant transcript, excluding the current user message. Treat assistant
previews as hypothetical unless the user confirmed them. If a ledger is supplied, use it and
return nulls for prior_state. Do not choose products or make calculations."""


OPENAI_BASE = "https://api.openai.com/v1"
# MIT Parley serves the same Responses API. gpt-4.1-mini is not offered there.
PARLEY_BASE = "https://parley.api.mit.edu/v1"
PARLEY_MODEL = "gpt-5.4-mini"


def configure_api_key(key=None):
    """Use an OpenAI key, or route every model call through MIT Parley for a Parley key.

    The key comes from the argument, OPENAI_API_KEY, or PARLEY_API_KEY, and is kept in this
    process only. Returns the provider name, or None when no key is configured.
    """
    key = (key or os.environ.get("OPENAI_API_KEY") or os.environ.get("PARLEY_API_KEY") or "").strip()
    if not key:
        return None
    os.environ["OPENAI_API_KEY"] = key
    if key.startswith("sk-parley-") or os.environ.get("PARLEY_API_KEY", "").strip() == key:
        os.environ.setdefault("PROCUREMENT_API_BASE", PARLEY_BASE)
        os.environ.setdefault("PROCUREMENT_MODEL", PARLEY_MODEL)
        os.environ.setdefault("PROCUREMENT_MARKET_MODEL", PARLEY_MODEL)
    return "Parley" if api_base() == PARLEY_BASE else "OpenAI"


def api_base():
    return os.environ.get("PROCUREMENT_API_BASE", OPENAI_BASE).rstrip("/")


class ModelCallError(ValueError):
    """A safe message plus machine-readable diagnostics for the run trace."""

    def __init__(self, category, message, **details):
        super().__init__(message)
        self.diagnostics = {"category": category, **{k: v for k, v in details.items() if v is not None}}


def request_id(headers):
    value = headers.get("x-request-id", "") if headers is not None else ""
    return value if re.fullmatch(r"req_[A-Za-z0-9_-]{1,128}", value) else None


def api_error_details(error):
    try:
        body = json.loads(error.read(8192))
    except (OSError, ValueError):
        return {}
    problem = body.get("error") if isinstance(body, dict) else None
    if not isinstance(problem, dict):
        return {}
    # Keep machine-readable identifiers only. Error messages may echo input or credentials.
    return {
        f"api_error_{field}": value
        for field in ("type", "code")
        if isinstance(value := problem.get(field), str)
        and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", value)
        and not value.startswith("sk_")
    }


def validate_plan(plan, *, response_request_id=None):
    valid = (isinstance(plan, dict) and set(plan) == set(PLAN_SCHEMA["required"])
             and plan["action"] in ACTIONS and isinstance(plan["ask_fields"], list)
             and all(field in FIELDS for field in plan["ask_fields"]))
    if valid:
        for name in ("prior_state", "changes"):
            values = plan[name]
            valid = (isinstance(values, dict) and set(values) == set(FIELDS)
                     and all(value is None or (type(value) is int and value > 0)
                             for value in values.values()))
            if not valid:
                break
    if not valid:
        raise ModelCallError("invalid_plan", "Structured output did not match the procurement plan.",
                             request_id=response_request_id)
    if len(set(plan["ask_fields"])) != len(plan["ask_fields"]):
        raise ModelCallError("invalid_plan", "Duplicate ask_fields.", request_id=response_request_id)
    return plan


def request_model_response(body):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ModelCallError("configuration", "OPENAI_API_KEY is required for live runs.")
    request = Request(api_base() + "/responses", data=json.dumps(body).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    response_request_id = None
    try:
        with urlopen(request, timeout=45) as response:
            response_request_id = request_id(response.headers)
            data = json.load(response)
    except HTTPError as error:
        details = api_error_details(error)
        reason = details.get("api_error_code") or details.get("api_error_type")
        raise ModelCallError("http", f"Model API returned HTTP {error.code}" + (f" ({reason})." if reason else "."),
                             http_status=error.code, request_id=request_id(error.headers), **details) from error
    except TimeoutError as error:
        raise ModelCallError("timeout", "Model API request timed out.", request_id=response_request_id) from error
    except URLError as error:
        timed_out = isinstance(error.reason, TimeoutError)
        raise ModelCallError("timeout" if timed_out else "network",
                             "Model API request timed out." if timed_out else "Could not reach the model API.") from error
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ModelCallError("invalid_api_json", "Model API returned invalid JSON.",
                             request_id=response_request_id) from error
    if not isinstance(data, dict):
        raise ModelCallError("invalid_api_json", "Model API returned an unexpected JSON object shape.",
                             request_id=response_request_id)
    if data.get("status") in ("failed", "incomplete", "cancelled"):
        raise ModelCallError("response_" + data["status"], "The model did not complete the response.",
                             request_id=response_request_id)
    return data, response_request_id


def request_structured(model, context, *, instructions, schema, name):
    body = {
        "model": model,
        "instructions": instructions,
        "input": json.dumps(context),
        "store": False,
        "text": {"format": {"type": "json_schema", "name": name,
                            "strict": True, "schema": schema}},
    }
    data, response_request_id = request_model_response(body)
    for item in data.get("output", []):
        for content in item.get("content", []):
            if content.get("type") == "refusal":
                raise ModelCallError("refusal", "The model refused the request.", request_id=response_request_id)
            if content.get("type") == "output_text":
                try:
                    plan = json.loads(content.get("text"))
                except (TypeError, json.JSONDecodeError) as error:
                    raise ModelCallError("invalid_plan_json", "The model plan was not valid JSON.",
                                         request_id=response_request_id) from error
                return (validate_plan(plan, response_request_id=response_request_id)
                        if schema is PLAN_SCHEMA else plan)
    raise ModelCallError("missing_output", "Model API returned no structured plan.", request_id=response_request_id)


def request_plan(model, context):
    return request_structured(model, context, instructions=INSTRUCTIONS,
                              schema=PLAN_SCHEMA, name="procurement_plan")


def explain_conflict(state, alternatives):
    sentences = [f"No product meets both the ${state['budget_usd']} budget and the "
                 f"{state['min_sheets']}-sheet minimum."]
    if option := alternatives["keep_budget"]:
        sentences.append(
            f"To keep the budget, lower the minimum to {option['relaxed_value']} sheets. "
            f"Product {option['product_id']} then qualifies, "
            f"{option['shortfall_vs_original_sheets']} sheets below the original minimum."
        )
    if option := alternatives["keep_capacity"]:
        sentences.append(
            f"To keep the sheet minimum, raise the budget to ${option['relaxed_value']}. "
            f"Product {option['product_id']} then qualifies, "
            f"${option['extra_budget_vs_original_usd']} above the original budget."
        )
    if any(alternatives.values()):
        sentences.append("Which requirement, if either, would you like to relax?")
    return " ".join(sentences)


def assistant_reply(action, ask_fields, selected, output):
    if action == "ask":
        questions = {"budget_usd": "What is your budget?",
                     "min_sheets": "How many sheets must it staple at once?"}
        return " ".join(questions[field] for field in ask_fields)
    if action == "discard_preview":
        return "I discarded the what-if scenario. Your confirmed requirements stay in place."
    prefix = "In the what-if scenario, " if action == "preview" else "Under your confirmed requirements, "
    if not selected:
        return prefix + "here is the trade-off. " + output["explanation"]
    return (f"{prefix}I recommend {selected['title']} at ${selected['price_usd']}, "
            f"with a capacity of {selected['capacity_sheets']} sheets.")


def validate_transition(plan, state, *, explicit_state, preview_state):
    reported = plan["prior_state"]
    if explicit_state:
        nonempty = [field for field in FIELDS if reported[field] is not None]
        if nonempty:
            raise ModelCallError("state_transition", "Ledger variant must return null prior_state values.",
                                 fields=nonempty)
    elif reported != state:
        mismatched = [field for field in FIELDS if reported[field] != state[field]]
        raise ModelCallError("state_reconstruction", "History variant reconstructed a different committed state.",
                             fields=mismatched)

    action = plan["action"]
    asked = plan["ask_fields"]
    changes = {field: value for field, value in plan["changes"].items() if value is not None}
    prior = state if explicit_state else reported
    updated = {**prior, **changes}
    complete_before = all(value is not None for value in state.values())
    complete_after = all(value is not None for value in updated.values())
    if action == "ask":
        if complete_before:
            raise ModelCallError("state_transition", "Cannot ask after intake is complete.")
        if complete_after:
            raise ModelCallError("state_transition", "Completing intake requires a commit action.")
        if not asked:
            raise ModelCallError("state_transition", "Ask must name at least one field.")
        known = [field for field in asked if updated[field] is not None]
        if known:
            raise ModelCallError("state_transition", "Cannot ask for an already known field.", fields=known)
        replaced = [field for field in changes if state[field] is not None and state[field] != updated[field]]
        if replaced:
            raise ModelCallError("state_transition", "Ask cannot replace confirmed intake values.", fields=replaced)
    else:
        if asked:
            raise ModelCallError("state_transition", f"{action} must not include ask_fields.")
        if action in ("commit", "preview") and not complete_after:
            raise ModelCallError("state_transition", f"Cannot {action} an incomplete request.")
        if action == "discard_preview":
            if changes:
                raise ModelCallError("state_transition", "Discard must not change requirements.")
            if preview_state is None:
                raise ModelCallError("state_transition", "Cannot discard without an active preview.")
    return updated


def make_agent(products, *, explicit_state, plan_request=request_plan):
    model = os.environ.get("PROCUREMENT_MODEL", "gpt-4.1-mini")
    history = []
    state = EMPTY.copy()
    version = 0
    preview_state = None

    def send(message):
        nonlocal state, version, preview_state
        context = {"transcript": history.copy(), "current_user_message": message}
        if explicit_state:
            context["committed_state"] = state.copy()
        plan = validate_plan(plan_request(model, context))
        action = plan["action"]
        try:
            updated = validate_transition(plan, state, explicit_state=explicit_state, preview_state=preview_state)
        except ModelCallError as error:
            error.diagnostics["rejected_plan"] = plan
            raise

        evaluated = None
        if action == "commit":
            version += int(version == 0 or updated != state)
            state = evaluated = updated
            preview_state = None
        elif action == "ask":
            state = updated
        elif action == "preview":
            preview_state = evaluated = updated
        elif action == "discard_preview":
            preview_state = None
        current = best_product(products, state) if all(v is not None for v in state.values()) else None
        scenario = best_product(products, evaluated) if action == "preview" else None
        selected = scenario if action == "preview" else current
        output = {
            "action": action,
            "model_version": version,
            "committed_state": state,
            "evaluated_state": evaluated,
            "status": ("feasible" if selected else "infeasible") if evaluated else "not_evaluated",
            "committed_recommendation_id": current["id"] if current else None,
            "scenario_recommendation_id": scenario["id"] if scenario else None,
        }
        if evaluated and not selected:
            alternatives = one_constraint_alternatives(products, evaluated)
            output["conflict"] = {"requirements": list(FIELDS), "alternatives": alternatives,
                                  "ask_user_which_to_relax": any(alternatives.values())}
            output["explanation"] = explain_conflict(evaluated, alternatives)
        reply = assistant_reply(action, plan["ask_fields"], selected, output)
        history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": reply}])
        return {"ask_fields": plan["ask_fields"], "output": output, "assistant_message": reply,
                "model_plan": plan}

    send.run_configuration = {"model": model, "variant": "ledger" if explicit_state else "history",
                              "context": "full_user_and_assistant_transcript"}
    return send


def make_history_agent(products):
    return make_agent(products, explicit_state=False)


def make_state_agent(products):
    return make_agent(products, explicit_state=True)
