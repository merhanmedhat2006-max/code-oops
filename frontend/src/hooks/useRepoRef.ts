import { useLocation, useParams } from "react-router-dom";

export type RepoMode = "demo" | "github";

export interface RepoRef {
  mode: RepoMode;
  owner: string;
  repo: string;
  /** Frontend URL prefix for this repository's pages. */
  base: string;
}

/**
 * DEMO and REAL repositories use different routes AND different API prefixes, so demo logic can never
 * affect a real analysis:
 *   demo  -> /demo/repo/:repo/...        -> /api/demo/:repo/...
 *   real  -> /repo/:owner/:repo/...      -> /api/repositories/:owner/:repo/...
 */
export function useRepoRef(): RepoRef {
  const { owner, repo } = useParams();
  const { pathname } = useLocation();
  if (pathname.startsWith("/demo/")) {
    return { mode: "demo", owner: "demo", repo: repo ?? "", base: `/demo/repo/${repo}` };
  }
  return { mode: "github", owner: owner ?? "", repo: repo ?? "", base: `/repo/${owner}/${repo}` };
}
