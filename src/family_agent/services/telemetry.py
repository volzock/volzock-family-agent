"""Export only route templates and bounded application attributes."""

import os
import time

from opentelemetry import metrics, trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator


def instrument(app, service):
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
        OTLPMetricExporter,
    )
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.logs import SeverityNumber
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource({"service.name": service})
    spans = TracerProvider(resource=resource)

    class ApplicationSpans(BatchSpanProcessor):
        def on_end(self, span):
            # Framework auto-instrumentation may include raw URL and query.
            if span.instrumentation_scope.name in {"family", "family_agent.services.delivery"}:
                super().on_end(span)

    spans.add_span_processor(ApplicationSpans(OTLPSpanExporter()))
    trace.set_tracer_provider(spans)
    logs = LoggerProvider(resource=resource)
    logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    logger = logs.get_logger("family")
    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=10000)
    metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[reader]))
    meter = metrics.get_meter("family")
    if service in {"agent", "planner", "identity", "lists", "notifications"}:
        from .storage import pool

        def waiting(options):
            yield metrics.Observation(
                pool().get_stats().get("requests_waiting", 0), {"service": service}
            )

        def backlog(options):
            with pool().connection(timeout=1) as db:
                row = db.execute("""SELECT count(*) AS pending,
                    count(*) FILTER(WHERE attempts>=10) AS failed FROM outbox""").fetchone()
            for state, count in row.items():
                yield metrics.Observation(count, {"service": service, "state": state})

        meter.create_observable_gauge("family_db_waiting", [waiting])
        meter.create_observable_gauge("family_outbox", [backlog])
        if service == "identity":

            def registrations(options):
                with pool().connection(timeout=1) as db:
                    rows = db.execute(
                        "SELECT status,count(*) AS n FROM registrations GROUP BY status"
                    ).fetchall()
                for row in rows:
                    yield metrics.Observation(row["n"], {"state": row["status"]})

            meter.create_observable_gauge("family_registrations", [registrations])
    duration = meter.create_histogram("family_request_duration", unit="s")
    requests = meter.create_counter("family_requests")
    tracer = trace.get_tracer("family")

    @app.middleware("http")
    async def record(request, call_next):
        start = time.monotonic()
        context = TraceContextTextMapPropagator().extract(request.headers)
        with tracer.start_as_current_span(
            "request",
            context=context,
            kind=trace.SpanKind.SERVER,
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            status = 500
            try:
                response = await call_next(request)
                status = response.status_code
                return response
            finally:
                route = getattr(request.scope.get("route"), "path", "unknown")
                elapsed = time.monotonic() - start
                attrs = {"http.route": route, "http.response.status_code": status, "service": service}
                span.update_name(route)
                span.set_attributes(attrs)
                if status >= 500:
                    span.set_status(trace.StatusCode.ERROR)
                requests.add(1, attrs)
                duration.record(elapsed, attrs)
                level = (
                    SeverityNumber.ERROR
                    if status >= 500
                    else SeverityNumber.WARN
                    if status >= 400
                    else SeverityNumber.INFO
                )
                ids = span.get_span_context()
                logger.emit(
                    body="http.request",
                    severity_number=level,
                    severity_text=level.name,
                    attributes={
                        **attrs,
                        "duration_ms": round(elapsed * 1000),
                        "trace_id": format(ids.trace_id, "032x"),
                        "span_id": format(ids.span_id, "016x"),
                    },
                )

    return spans, logs, metrics.get_meter_provider()
