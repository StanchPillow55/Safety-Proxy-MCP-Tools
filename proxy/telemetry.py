import os
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


# Try to import OTLP exporters (HTTP first, then gRPC). Not all environments have both packages.
try:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter as _HTTP_OTLP
except Exception:
    _HTTP_OTLP = None

try:
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter as _GRPC_OTLP
except Exception:
    _GRPC_OTLP = None


tracer = None


def init_otel(service_name: str = "safety-proxy"):
    """Initialize OpenTelemetry tracer provider and export spans.

    This function will attempt to use the OTLP HTTP exporter if available, otherwise
    the OTLP gRPC exporter. If neither is installed, tracing is initialized without
    a remote exporter (local/no-op exporter).
    """
    global tracer
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", None)
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)

    exporter = None
    # Prefer HTTP exporter when endpoint looks like an HTTP URL
    if otlp_endpoint and otlp_endpoint.startswith("http") and _HTTP_OTLP is not None:
        try:
            exporter = _HTTP_OTLP(endpoint=otlp_endpoint)
        except Exception:
            exporter = None

    # Fallback to gRPC exporter if HTTP exporter not available
    if exporter is None and _GRPC_OTLP is not None:
        try:
            # gRPC exporter expects host:port (not an http URL). If an HTTP URL was
            # provided fall back to default gRPC endpoint.
            grpc_endpoint = os.getenv("OTEL_EXPORTER_OTLP_GRPC_ENDPOINT", None)
            if grpc_endpoint:
                exporter = _GRPC_OTLP(endpoint=grpc_endpoint)
            else:
                exporter = _GRPC_OTLP()
        except Exception:
            exporter = None

    if exporter is not None:
        processor = BatchSpanProcessor(exporter)
        provider.add_span_processor(processor)
    else:
        # No exporter available; proceed with provider but warn (local dev fallback)
        try:
            print("otel: no OTLP exporter available; tracing will be local/no-op")
        except Exception:
            pass

    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer(__name__)
