import axios, { AxiosError } from "axios";

import type { ClusterList, HealthResponse, InvestigateResponse, Problem } from "@/types";

export const apiClient = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8001",
  timeout: 20_000,
});

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await apiClient.get<HealthResponse>("/health");
  return data;
}

export async function getClusters(token: string): Promise<ClusterList> {
  const { data } = await apiClient.get<ClusterList>("/clusters", {
    headers: { Authorization: `Bearer ${token}` },
  });
  return { clusters: data?.clusters ?? [], kubeconfig: data?.kubeconfig ?? "" };
}

// Investigation = kubectl evidence + an LLM call that may be retried, so allow up to 4 minutes.
const INVESTIGATE_TIMEOUT_MS = 240_000;

export async function investigate(
  token: string,
  body: { context: string; namespace?: string; investigation_id: string },
): Promise<InvestigateResponse> {
  const { data } = await apiClient.post<InvestigateResponse>("/investigate", body, {
    timeout: INVESTIGATE_TIMEOUT_MS,
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!data || typeof data !== "object" || !data.investigation) {
    throw new ProblemError({
      code: "empty_response",
      title: "Empty answer from the backend",
      message: "The backend replied, but without any investigation data.",
      hints: ["Try again", "Check the logs: docker compose logs backend"],
    });
  }
  return data;
}

/** An error that is already explained for the user. */
export class ProblemError extends Error {
  constructor(public problem: Problem) {
    super(problem.title);
  }
}

export const SESSION_EXPIRED: Problem = {
  code: "auth",
  title: "Please sign in again",
  message: "Your session is missing or has expired.",
  hints: [],
};

function problem(code: string, title: string, message: string, hints: string[] = []): Problem {
  return { code, title, message, hints };
}

function isProblem(value: unknown): value is Problem {
  return typeof value === "object" && value !== null && "title" in value && "message" in value;
}

/** Turn any error into a title, one sentence and things to check. Never a stack trace. */
export function toProblem(error: unknown): Problem {
  if (error instanceof ProblemError) return error.problem;
  if (error instanceof AxiosError) {
    if (error.code === "ECONNABORTED") {
      return problem("timeout", "The investigation timed out", "The backend took too long to answer.",
        ["Try again", "Investigate a single namespace"]);
    }
    if (!error.response) {
      return problem("backend_down", "Can't reach the backend", "No answer from the API on port 8001.",
        ["Check it is running: docker compose ps", "Start it: docker compose up --build -d"]);
    }
    const { status, data } = error.response;
    const detail = (data as { detail?: unknown } | undefined)?.detail;
    if (status === 401) return SESSION_EXPIRED;
    if (isProblem(detail)) return { ...detail, hints: detail.hints ?? [] };
    if (status === 422) {
      return problem("invalid", "Invalid input", "Check the namespace name: lowercase letters, numbers and dashes.");
    }
    if (typeof detail === "string") return problem("backend", "The request failed", detail);
    return problem("backend", "The request failed", `The backend returned HTTP ${status}.`);
  }
  // Never show raw exception text to the user; keep it in the console for debugging.
  console.error(error);
  return problem("unknown", "Something went wrong", "An unexpected error happened in the browser.", ["Reload the page and try again"]);
}
