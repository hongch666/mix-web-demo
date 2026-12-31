/** 表格列设置子图契约 */
export const tableSettingsTypeDefs = `
  extend schema @link(url: "https://specs.apollo.dev/federation/v2.3")

  scalar JSON

  type TableSettings {
    id: ID!
    userId: ID!
    tableKey: String!
    columns: JSON!
    createAt: String!
    updateAt: String!
  }

  type Query {
    tableSettings(tableKey: String!): TableSettings
  }
`;
