import { ErrorIds, Messages } from "src/common/constants";
import { GraphQLError, Kind, OperationTypeNode, parse } from "graphql";
import type { FragmentDefinitionNode, SelectionSetNode } from "graphql";
import { operationRoots } from "./supergraph.generated";

/** 对外允许的查询名和根字段绑定于已发布的查询清单 */
export function validateGraphqlRequest(body: unknown): string {
  if (!body || typeof body !== "object" || Array.isArray(body)) {
    throw requestError(Messages.GRAPHQL_BODY_INVALID);
  }
  const { query, operationName } = body as Record<string, unknown>;
  if (
    typeof query !== "string" ||
    Buffer.byteLength(query) > 65536 ||
    typeof operationName !== "string" ||
    !Object.hasOwn(operationRoots, operationName)
  ) {
    throw requestError(Messages.GRAPHQL_QUERY_NOT_ALLOWED);
  }
  const ast = parse(query, { maxTokens: 4000 });
  const fragments = new Map<string, FragmentDefinitionNode>();
  const operations = ast.definitions.filter((definition) => {
    if (definition.kind === Kind.FRAGMENT_DEFINITION) {
      fragments.set(definition.name.value, definition);
    }
    return definition.kind === Kind.OPERATION_DEFINITION;
  });
  const [operation] = operations;
  if (
    operations.length !== 1 ||
    operation?.operation !== OperationTypeNode.QUERY ||
    operation.name?.value !== operationName
  ) {
    throw requestError(Messages.GRAPHQL_OPERATION_INVALID);
  }
  let fields = 0;
  let aliases = 0;
  let selections = 0;
  let rootFields = 0;
  const activeFragments = new Set<string>();

  function check(set: SelectionSetNode, depth: number): void {
    for (const node of set.selections) {
      if (++selections > 350 || depth > 8) {
        throw requestError(Messages.GRAPHQL_COMPLEXITY_EXCEEDED);
      }
      if (node.kind === Kind.FIELD) {
        if (++fields > 160 || (node.alias && ++aliases > 12)) {
          throw requestError(Messages.GRAPHQL_FIELDS_EXCEEDED);
        }
        if (depth === 1 && node.name.value !== "__typename") {
          if (
            ++rootFields > 1 ||
            node.name.value !== operationRoots[operationName as string]
          ) {
            throw requestError(Messages.GRAPHQL_ROOT_MISMATCH);
          }
        }
        if (node.selectionSet) {
          check(node.selectionSet, depth + 1);
        }
      } else if (node.kind === Kind.INLINE_FRAGMENT) {
        check(node.selectionSet, depth);
      } else {
        const name = node.name.value;
        const fragment = fragments.get(name);
        if (!fragment || activeFragments.has(name)) {
          throw requestError(Messages.GRAPHQL_FRAGMENT_INVALID);
        }
        activeFragments.add(name);
        check(fragment.selectionSet, depth);
        activeFragments.delete(name);
      }
    }
  }
  check(operation.selectionSet, 1);
  return operationName;
}

function requestError(message: string): GraphQLError {
  return new GraphQLError(message, {
    extensions: {
      code: ErrorIds.BAD_USER_INPUT,
      httpStatus: 400,
      msg: message,
    },
  });
}
