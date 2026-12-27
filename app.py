"""Flask entry point. Local live mode is enabled only by python app.py."""
import os
from flask import Flask, Response, jsonify, render_template, request, stream_with_context
from webapp.pipeline import run, demo_events, MAX_SOURCES, MAX_EVENTS
from webapp.network import allowed_hosts
from secrets import compare_digest

def create_app(local=False):
    app = Flask(__name__)
    hosted_live = os.getenv("EVENTLENS_LIVE", "false") == "true"
    access_password = os.getenv("EVENTLENS_ACCESS_PASSWORD")

    if hosted_live and not local and not access_password:
        raise RuntimeError("Hosted access password is missing.")

    app.config.update(
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        LIVE_ENABLED=local or hosted_live,
        SUMMARY_ENABLED=local or hosted_live,
    )
    
    @app.before_request
    def protect_hosted_access():
        if local or not hosted_live:
            return None

        auth = request.authorization

        if (
            not auth
            or auth.type != "basic"
            or auth.username != "eventlens"
            or not compare_digest(
                (auth.password or "").encode(),
                access_password.encode(),
            )
        ):
            return Response(
                "Authentication required.",
                status=401,
                headers={
                    "WWW-Authenticate": 'Basic realm="EventLens"'
                },
            )

    @app.get("/")
    def index():
        return render_template("index.html", live=app.config["LIVE_ENABLED"],
                               max_sources=MAX_SOURCES, max_events=MAX_EVENTS)

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.post("/api/generate")
    def generate():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Send a JSON object."), 400
        mode = data.get("mode")
        if mode not in {"live", "demo", "saved"}:
            return jsonify(error="Choose a valid source mode."), 400
        if mode == "live" and not app.config["LIVE_ENABLED"]:
            return jsonify(error="Live extraction is unavailable in this deployment."), 403
        urls = data.get("urls", [])
        if mode == "live":
            if (not isinstance(urls, list) or not 1 <= len(urls) <= MAX_SOURCES
                    or any(not isinstance(url, str) or len(url) > 2048 for url in urls)):
                return jsonify(error=f"Enter 1 to {MAX_SOURCES} valid URLs."), 400
        if mode == "saved":
            records = data.get("events")
            if (not isinstance(records, list) or not 1 <= len(records) <= MAX_EVENTS
                    or any(not isinstance(event, dict) for event in records)):
                return jsonify(error=f"Select a JSON array containing 1 to {MAX_EVENTS} events."), 400
        return Response(stream_with_context(run(
            mode=mode, urls=urls if mode == "live" else [],
            saved=data.get("events") if mode == "saved" else None,
            enrich=data.get("enrich") is True,
            summarize=app.config["SUMMARY_ENABLED"],
            hosts=allowed_hosts(),
        )), mimetype="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


    @app.post("/api/validate")
    def validate():
        from newsletter.validator import validate_summary

        data = request.get_json(silent=True) or {}
        summary = data.get("summary", "")

        if not isinstance(summary, str):
            return jsonify(error="Invalid summary"), 400

        issues = validate_summary(summary)

        # Keep word count observations separate from review warnings
        review = [issue for issue in issues if not issue.startswith("Expected")]

        return jsonify({"review": review})

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
        return response

    return app


# WSGI deployments default to a demo and uploaded JSON, not public network access.
app = create_app()

if __name__ == "__main__":
    create_app(local=True).run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
