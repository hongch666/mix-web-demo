package com.hcsy.spring.common.constants;

/**
 * 同步目标常量，用于同步事件消息的 target 字段与日志标识
 */
public final class SyncTarget {

    // ===== 同步目标 =====

    /** 同步目标：ElasticSearch */
    public static final String ES = "es";

    /** 同步目标：向量库 */
    public static final String VECTOR = "vector";

    /** 同步目标：Neo4j 知识图谱 */
    public static final String NEO4J = "neo4j";

    /** 同步目标：ClickHouse 数仓 */
    public static final String WAREHOUSE = "warehouse";

    /** 禁止实例化同步目标常量类 */
    private SyncTarget() {
    }
}
