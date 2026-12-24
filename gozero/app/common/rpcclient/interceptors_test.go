package rpcclient

import (
	"context"
	"errors"
	"testing"

	"app/common/keys"

	"github.com/stretchr/testify/assert"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	otelcodes "go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/propagation"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/wrapperspb"
)

func attrString(attrs []attribute.KeyValue, key string) string {
	for _, kv := range attrs {
		if string(kv.Key) == key {
			return kv.Value.Emit()
		}
	}
	return ""
}

func TestOTelClientInterceptorPropagatesTraceparentAndRecordsStatus(t *testing.T) {
	exporter := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exporter))
	prevTP := otel.GetTracerProvider()
	prevProp := otel.GetTextMapPropagator()
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.TraceContext{})
	t.Cleanup(func() {
		_ = tp.Shutdown(context.Background())
		otel.SetTracerProvider(prevTP)
		otel.SetTextMapPropagator(prevProp)
	})

	traceID, err := oteltrace.TraceIDFromHex("4bf92f3577b34da6a3ce929d0e0e4736")
	assert.NoError(t, err)
	spanID, err := oteltrace.SpanIDFromHex("00f067aa0ba902b7")
	assert.NoError(t, err)
	parent := oteltrace.NewSpanContext(oteltrace.SpanContextConfig{TraceID: traceID, SpanID: spanID, TraceFlags: oteltrace.FlagsSampled})
	ctx := oteltrace.ContextWithRemoteSpanContext(context.Background(), parent)

	var capturedMD metadata.MD
	err = otelUnaryClientInterceptor(ctx, "/spring.user.UserInternalService/GetUsersByIds", wrapperspb.String("a"), wrapperspb.String("b"),
		&grpc.ClientConn{}, func(ic context.Context, method string, req, reply any, cc *grpc.ClientConn, opts ...grpc.CallOption) error {
			capturedMD, _ = metadata.FromOutgoingContext(ic)
			return nil
		})
	assert.NoError(t, err)

	tpVals := capturedMD.Get("traceparent")
	assert.Len(t, tpVals, 1)
	assert.Regexp(t, `^00-4bf92f3577b34da6a3ce929d0e0e4736-[0-9a-f]{16}-01$`, tpVals[0])

	spans := exporter.GetSpans()
	assert.Len(t, spans, 1)
	assert.Equal(t, oteltrace.SpanKindClient, spans[0].SpanKind)
	assert.Equal(t, traceID.String(), spans[0].SpanContext.TraceID().String())
	assert.Equal(t, "grpc", attrString(spans[0].Attributes, "rpc.system"))
	assert.Equal(t, "0", attrString(spans[0].Attributes, "rpc.grpc.status_code"))

	err = otelUnaryClientInterceptor(context.Background(), "/test.Service/Err", nil, nil, &grpc.ClientConn{}, func(ic context.Context, method string, req, reply any, cc *grpc.ClientConn, opts ...grpc.CallOption) error {
		return status.Error(codes.Unavailable, "unavailable")
	})
	assert.Equal(t, codes.Unavailable, status.Code(err))
	spans = exporter.GetSpans()
	assert.Len(t, spans, 2)
	assert.Equal(t, otelcodes.Error, spans[1].Status.Code)
	assert.Equal(t, "14", attrString(spans[1].Attributes, "rpc.grpc.status_code"))
}

func TestAuthClientInterceptorInjectsHeadersAndFailsOnTokenError(t *testing.T) {
	var gotTokenUser int64
	var gotTokenSvc string
	c := NewClient(Config{
		ServiceName: "gozero",
		TokenGenerator: func(userID int64, serviceName string) (string, error) {
			gotTokenUser = userID
			gotTokenSvc = serviceName
			return "signed-jwt", nil
		},
	})

	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(0))
	ctx = metadata.AppendToOutgoingContext(ctx, "existing-key", "existing-val")
	var invokerCalled bool
	var gotMD metadata.MD
	err := c.authUnaryClientInterceptor(ctx, "/m", nil, nil, nil, func(ic context.Context, method string, req, reply any, cc *grpc.ClientConn, opts ...grpc.CallOption) error {
		invokerCalled = true
		gotMD, _ = metadata.FromOutgoingContext(ic)
		return nil
	})
	assert.NoError(t, err)
	assert.True(t, invokerCalled)
	assert.Equal(t, int64(-1), gotTokenUser)
	assert.Equal(t, "gozero", gotTokenSvc)
	assert.Equal(t, []string{"Bearer signed-jwt"}, gotMD.Get("internal-token"))
	assert.Equal(t, []string{"0"}, gotMD.Get("x-user-id"))
	assert.Equal(t, []string{"existing-val"}, gotMD.Get("existing-key"))

	c.Configure(Config{ServiceName: "gozero", TokenGenerator: func(int64, string) (string, error) { return "", errors.New("sign failed") }})
	invokerCalled = false
	err = c.authUnaryClientInterceptor(ctx, "/m", nil, nil, nil, func(context.Context, string, any, any, *grpc.ClientConn, ...grpc.CallOption) error {
		invokerCalled = true
		return nil
	})
	assert.Equal(t, codes.Unauthenticated, status.Code(err))
	assert.False(t, invokerCalled)
}

func TestMetadataCarrierAndHelpers(t *testing.T) {
	carrier := metadataCarrier{}
	carrier.Set("TraceParent", "00-abc")
	assert.Equal(t, "00-abc", carrier.Get("traceparent"))
	assert.Contains(t, carrier.Keys(), "traceparent")

	svc, method := splitFullMethod("a.b.Svc/Do")
	assert.Equal(t, "a.b.Svc", svc)
	assert.Equal(t, "Do", method)
	svc2, method2 := splitFullMethod("weird")
	assert.Equal(t, "weird", svc2)
	assert.Empty(t, method2)

	host, port := splitTargetAddress("passthrough:///127.0.0.1:18081")
	assert.Equal(t, "127.0.0.1", host)
	assert.Equal(t, 18081, port)
	host2, port2 := splitTargetAddress("bad")
	assert.Equal(t, "bad", host2)
	assert.Equal(t, 0, port2)
}
