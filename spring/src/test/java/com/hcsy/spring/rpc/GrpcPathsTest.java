package com.hcsy.spring.rpc;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class GrpcPathsTest {

    @Test
    void normalizesAndFormatsWireNamesWithAndWithoutLeadingSlash() {
        assertThat(GrpcPaths.normalize("/a.B/C")).isEqualTo("/a.B/C");
        assertThat(GrpcPaths.normalize("a.B/C")).isEqualTo("/a.B/C");
        assertThat(GrpcPaths.wireName("/a.B/C")).isEqualTo("a.B/C");
        assertThat(GrpcPaths.wireName("a.B/C")).isEqualTo("a.B/C");
        assertThat(GrpcPaths.serviceFullName("a.B/C")).isEqualTo("a.B");
        assertThat(GrpcPaths.serviceFullName("/a.B/C")).isEqualTo("a.B");
        assertThat(GrpcPaths.serviceFullName("C")).isEqualTo("C");
        assertThat(GrpcPaths.methodName("a.B/C")).isEqualTo("C");
        assertThat(GrpcPaths.methodName("/a.B/C")).isEqualTo("C");
        assertThat(GrpcPaths.methodName("C")).isEqualTo("C");
    }
}
