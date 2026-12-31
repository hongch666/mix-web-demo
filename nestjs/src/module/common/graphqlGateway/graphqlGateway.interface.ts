export interface GraphqlRequestContext {
  userId: number;
  headers: Headers;
  signal: AbortSignal;
}
