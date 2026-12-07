"""Run the procurement classroom demo on a local browser."""

import argparse
from getpass import getpass
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock

from procurement_benchmark import FIXTURE, evaluation_report, verify_catalog
from procurement_chat import agent as make_chat_agent
from procurement_llm_adapter import configure_api_key
from procurement_forecast import office_forecasts
from procurement_history import DATA, historical_baseline
from procurement_llm_adapter import assistant_reply
from procurement_playground import FACTORIES
from procurement_runner import run_case
from procurement_trial import toner_trial
import procurement_finance as finance

WEB = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/assets/studio.css": ("studio.css", "text/css"),
    **{
        f"/assets/{name}.js": (f"{name}.js", "text/javascript")
        for name in ("navigation", "chat", "history", "benchmark", "finance")
    },
}
CASE_NAMES = {
    "preview_budget_then_conflict": "Preview the budget, then hit a conflict",
    "commit_budget_then_feasible": "Confirm the budget, then find a match",
    "feasible_capacity_update": "Preview and confirm a capacity change",
    "discard_budget_preview": "Discard a budget preview",
}


class Studio:
    def __init__(self):
        benchmark = json.loads(FIXTURE.read_text())
        verify_catalog(benchmark)
        self.products = benchmark["catalog"]["products"]
        self.catalog = {product["id"]: product for product in self.products}
        self.cases = {case["id"]: case for case in benchmark["cases"]}
        self.sessions = {}
        self.live = bool(os.environ.get("OPENAI_API_KEY"))

    def agent(self, variant):
        if variant not in FACTORIES:
            raise ValueError("Choose a valid agent.")
        if variant != "rule" and not self.live:
            raise ValueError("Set OPENAI_API_KEY in the terminal before starting a live agent.")
        send = FACTORIES[variant](self.products)

        def exchange(message):
            response = send(message)
            output = response["output"]
            action = output["action"]
            key = "scenario_recommendation_id" if action == "preview" else "committed_recommendation_id"
            if "assistant_message" not in response:
                response["assistant_message"] = assistant_reply(
                    action, response["ask_fields"], self.catalog.get(output[key]), output
                )
            return response

        if hasattr(send, "run_configuration"):
            exchange.run_configuration = send.run_configuration
        return exchange

    def start(self, variant):
        send = make_chat_agent() if variant == "chat" else self.agent(variant)
        session_id = token_urlsafe(24)
        self.sessions[session_id] = (Lock(), send)
        return {"session_id": session_id}

    def turn(self, session_id, message):
        if session_id not in self.sessions:
            raise ValueError("This conversation has expired. Start a new chat.")
        if not isinstance(message, str) or not 0 < len(message.strip()) <= 2000:
            raise ValueError("Enter a message between 1 and 2,000 characters.")
        lock, send = self.sessions[session_id]
        with lock:
            return send(message.strip())

    def replay(self, case_id, variants):
        if case_id not in self.cases:
            raise ValueError("Choose a valid benchmark case.")
        case = self.cases[case_id]
        runs = []
        for variant in variants:
            trace = run_case(case, self.agent(variant))
            runs.append({"variant": variant, "trace": trace, "score": evaluation_report(case, trace)})
        return {"runs": runs}


def finance_request(path, data):
    """Finance manager tab: every figure comes from procurement_finance."""
    department, attribute = data["department"], bool(data.get("attribute"))
    if path == "/finance/summary":
        return finance.summary(department, attribute)
    if path == "/finance/preview":
        return finance.preview(department, attribute, data.get("params"))
    if path == "/finance/save":
        return finance.save_plan(department, attribute, data.get("params"))
    if path == "/finance/lines":
        fiscal = data.get("fiscal_year")
        return finance.lines(department, attribute, data.get("target"), int(fiscal) if fiscal else None,
                             limit=min(int(data.get("limit", 12)), 50))
    if path == "/finance/ask":
        return finance.answer(department, attribute, data["message"], data.get("draft"), data.get("recent") or (),
                              data.get("override"))
    raise ValueError("Unknown finance request.")


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, data, mime="application/json"):
        body = json.dumps(data).encode() if mime == "application/json" else data
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def local_request(self):
        host = f"127.0.0.1:{self.server.server_port}"
        origin = self.headers.get("Origin")
        if self.headers.get("Host") == host and origin in (None, f"http://{host}"):
            return True
        self.respond(403, {"error": f"Open http://{host} to use this demo."})
        return False

    def do_GET(self):
        if not self.local_request():
            return
        studio = self.server.studio
        if self.path == "/":
            self.respond(200, (WEB / "procurement_chat.html").read_bytes(), "text/html")
        elif self.path in ASSETS:
            filename, mime = ASSETS[self.path]
            self.respond(200, (WEB / filename).read_bytes(), mime)
        elif self.path in ("/history", "/benchmark"):
            self.send_response(302)
            self.send_header("Location", "/#" + self.path[1:])
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/history/data":
            if not DATA.is_file():
                self.respond(404, {"error": "The San Diego source CSV is missing from data/raw."})
                return
            self.respond(200, historical_baseline())
        elif self.path == "/history/toner-trial":
            try:
                self.respond(200, toner_trial())
            except (OSError, ValueError) as error:
                self.respond(422, {"error": str(error)})
        elif self.path == "/history/forecast":
            if not DATA.is_file():
                self.respond(404, {"error": "The San Diego source CSV is missing from data/raw."})
                return
            self.respond(200, office_forecasts())
        elif self.path == "/history/categories":
            if not DATA.is_file():
                self.respond(404, {"error": "The San Diego source CSV is missing from data/raw."})
                return
            self.respond(200, finance.commodity_categories())
        elif self.path == "/finance/departments":
            if not DATA.is_file():
                self.respond(404, {"error": "The San Diego source CSV is missing from data/raw."})
                return
            self.respond(200, {"departments": finance.departments(), "live": studio.live})
        elif self.path == "/config":
            self.respond(200, {
                "live": studio.live, "products": studio.products, "cases": CASE_NAMES,
                "model": os.environ.get("PROCUREMENT_MODEL", "gpt-4.1-mini"),
            })
        else:
            self.respond(404, {"error": "Page not found."})

    def do_POST(self):
        if not self.local_request():
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(415, {"error": "Expected a JSON request."})
            return
        studio = self.server.studio
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 12000:
                raise ValueError("The request is empty or too large.")
            data = json.loads(self.rfile.read(size))
            if self.path == "/start":
                result = studio.start(data["variant"])
            elif self.path == "/turn":
                result = studio.turn(data["session_id"], data["message"])
            elif self.path == "/replay":
                result = studio.replay(data["case_id"], [data["variant"]])
            elif self.path == "/compare":
                result = studio.replay(data["case_id"], ["history", "ledger"])
            elif self.path.startswith("/finance/"):
                result = finance_request(self.path, data)
            else:
                self.respond(404, {"error": "Page not found."})
                return
        except (KeyError, TypeError, ValueError) as error:
            self.respond(400, {"error": str(error), "details": getattr(error, "diagnostics", {})})
            return
        self.respond(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--prompt-api-key", action="store_true",
                        help="Ask for an OpenAI or MIT Parley API key without displaying it. Keep it in this process only.")
    parser.add_argument("--web-search", action="store_true",
                        help="Enable on-demand public supplier search in GPT mode.")
    args = parser.parse_args()
    if args.prompt_api_key:
        key = getpass("OpenAI or Parley API key (input hidden): ").strip()
        if not key:
            parser.error("Enter an API key or start without --prompt-api-key.")
        provider = configure_api_key(key)
    else:
        provider = configure_api_key()
    if provider:
        print(f"Live mode through {provider} · model {os.environ.get('PROCUREMENT_MODEL', 'gpt-4.1-mini')}", flush=True)
    if args.web_search:
        if not provider:
            parser.error("--web-search requires a configured API key.")
        os.environ["PROCUREMENT_WEB_SEARCH"] = "1"
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.studio = Studio()
        print(f"Open http://127.0.0.1:{server.server_port} in your browser. Ctrl-C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
