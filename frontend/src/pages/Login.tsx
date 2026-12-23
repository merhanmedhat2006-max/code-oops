import { useSearchParams, Link } from "react-router-dom";

export default function Login() {
  const [params] = useSearchParams();
  const error = params.get("error");

  return (
    <div className="min-h-screen flex items-center justify-center px-6">
      <div className="max-w-md text-center">
        <h1 className="text-2xl font-semibold mb-3">Sign-in failed</h1>
        <p className="text-slate-400 mb-6">
          {error === "token_exchange_failed" && "GitHub could not verify the authorization code. Please try again."}
          {error === "github_user_fetch_failed" && "Could not fetch your GitHub profile. Please try again."}
          {error === "missing_code" && "GitHub did not return an authorization code."}
          {error === "access_denied" && "You cancelled the GitHub authorization."}
          {error === "invalid_state" && "The sign-in request could not be verified (it may have expired). Please try again."}
          {error === "github_not_configured" && "GitHub OAuth is not configured on the server. Use Try Demo, or set GITHUB_CLIENT_ID / GITHUB_CLIENT_SECRET."}
          {error === "github_unreachable" && "Could not reach GitHub. Please try again."}
          {error === "bad_verification_code" && "The GitHub authorization code expired. Please try again."}
          {!error && "Something went wrong signing in with GitHub."}
        </p>
        <Link to="/" className="text-accent underline underline-offset-4">
          Back to home
        </Link>
      </div>
    </div>
  );
}
