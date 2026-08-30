import { ApiError } from "@/lib/api/client";

const AI_PROVIDER_MESSAGES: Record<string, string> = {
  EMBEDDING_PROVIDER_NOT_CONFIGURED:
    "Le fournisseur d’embeddings n’est pas configuré. Vérifiez la configuration côté serveur.",
  EMBEDDING_PROVIDER_AUTHENTICATION_FAILED:
    "L’authentification du fournisseur d’embeddings a échoué. La clé API est absente, invalide ou expirée.",
  EMBEDDING_PROVIDER_RATE_LIMITED:
    "Le fournisseur d’embeddings a atteint sa limite de requêtes. Réessayez dans quelques instants.",
  EMBEDDING_PROVIDER_UNAVAILABLE:
    "Le service d’embeddings est temporairement indisponible. Réessayez dans quelques instants.",
  EMBEDDING_PROVIDER_INVALID_RESPONSE:
    "Le fournisseur d’embeddings a renvoyé une réponse invalide.",
  RERANKER_NOT_CONFIGURED:
    "Le reranker n’est pas configuré. Vérifiez la configuration côté serveur.",
  RERANKER_PROVIDER_NOT_CONFIGURED:
    "Le reranker n’est pas configuré. Vérifiez la configuration côté serveur.",
  RERANKER_PROVIDER_AUTHENTICATION_FAILED:
    "L’authentification du reranker a échoué. Vérifiez sa clé API côté serveur.",
  RERANKER_PROVIDER_RATE_LIMITED:
    "Le reranker a atteint sa limite de requêtes. Réessayez dans quelques instants.",
  RERANKER_PROVIDER_UNAVAILABLE:
    "Le service de reranking est temporairement indisponible. Réessayez dans quelques instants.",
  RERANKER_PROVIDER_INVALID_RESPONSE:
    "Le reranker a renvoyé une réponse invalide.",
  LLM_PROVIDER_NOT_CONFIGURED:
    "Le modèle de langage n’est pas configuré. Vérifiez la configuration côté serveur.",
  LLM_PROVIDER_AUTHENTICATION_FAILED:
    "L’authentification du modèle de langage a échoué. La clé API est absente, invalide ou expirée.",
  LLM_PROVIDER_RATE_LIMITED:
    "Le modèle de langage a atteint sa limite de requêtes. Réessayez dans quelques instants.",
  LLM_PROVIDER_UNAVAILABLE:
    "Le modèle de langage est temporairement indisponible. Réessayez dans quelques instants.",
  LLM_PROVIDER_INVALID_RESPONSE:
    "Le modèle de langage a renvoyé une réponse invalide. Réessayez ou contactez un administrateur si le problème persiste.",
};

export function aiProviderErrorMessage(
  error: unknown,
  fallback = "Le service IA n’a pas pu traiter la requête.",
): string {
  if (!(error instanceof ApiError)) {
    return error instanceof Error ? error.message : fallback;
  }
  return AI_PROVIDER_MESSAGES[error.code] ?? error.message ?? fallback;
}
