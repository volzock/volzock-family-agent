"""Capture serialized OTLP before the network boundary in an isolated interpreter."""

import os
import subprocess
import sys


def test_private_payloads_excluded(home):
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from unittest.mock import patch
from fastapi import FastAPI,Response
from fastapi.testclient import TestClient
from family_agent.services.telemetry import instrument
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
import requests

app=FastAPI()
@app.post("/api/items/{item}")
def item(item:str,body:dict):
    return Response(status_code=409)

sent={}
def capture(self,request,**kwargs):
    sent[request.url.rsplit("/",1)[1]]=request.body
    r=requests.Response()
    r.status_code=200
    r._content=b""
    return r

with patch.object(requests.Session,"send",capture):
    providers=instrument(app,"gateway")
    with TestClient(app) as client:
        response=client.post("/api/items/SYNTHETIC_ITEM?note=SYNTHETIC_NOTE",json={"text":"SYNTHETIC_BODY"},headers={"Cookie":"id=SYNTHETIC_COOKIE"})
        assert response.status_code==409
    for provider in providers:
        provider.force_flush()
        provider.shutdown()
    assert set(sent)=={"traces","logs","metrics"}
    assert all(b"SYNTHETIC_" not in payload for payload in sent.values())
    span=ExportTraceServiceRequest.FromString(sent["traces"]).resource_spans[0].scope_spans[0].spans[0]
    record=ExportLogsServiceRequest.FromString(sent["logs"]).resource_logs[0].scope_logs[0].log_records[0]
    assert record.trace_id==span.trace_id and span.trace_id
    assert span.name=="/api/items/{item}" and record.severity_text=="WARN"
""",
        ],
        check=True,
        env={**os.environ, "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:1"},
    )
