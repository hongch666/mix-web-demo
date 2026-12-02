// ===== 用户 =====
// User：id 为整数，name、email、phone、role、img、signature、createdAt、updatedAt 为字符串
// phone 作为普通属性写入，手机号唯一性由 MySQL 用户表保证
CREATE CONSTRAINT user_id_unique IF NOT EXISTS FOR (u:User) REQUIRE u.id IS UNIQUE;

// ===== 分类 =====
// Category：id 为整数，name、updatedAt 为字符串
CREATE CONSTRAINT category_id_unique IF NOT EXISTS FOR (c:Category) REQUIRE c.id IS UNIQUE;

// SubCategory：id、categoryId 为整数，name、updatedAt 为字符串
CREATE CONSTRAINT sub_category_id_unique IF NOT EXISTS FOR (s:SubCategory) REQUIRE s.id IS UNIQUE;

// ===== 文章与标签 =====
// Article：id、views 为整数，title、tags、status、createAt、updateAt、contentHash、updatedAt 为字符串
CREATE CONSTRAINT article_id_unique IF NOT EXISTS FOR (a:Article) REQUIRE a.id IS UNIQUE;

// Tag：name 为字符串
CREATE CONSTRAINT tag_name_unique IF NOT EXISTS FOR (t:Tag) REQUIRE t.name IS UNIQUE;

// ===== 关系方向与属性 =====
(:SubCategory)-[:BELONGS_TO]->(:Category)
(:Article)-[:BELONGS_TO]->(:SubCategory)
(:Article)-[:PUBLISHED_BY]->(:User)
(:Article)-[:TAGGED_AS]->(:Tag)
(:User)-[:LIKES { createdAt: STRING }]->(:Article)
(:User)-[:COLLECTS { createdAt: STRING }]->(:Article)
(:User)-[:COMMENTED_ON { commentId: INTEGER, createdAt: STRING }]->(:Article)
(:User)-[:FOLLOWS { createdAt: STRING }]->(:User)
