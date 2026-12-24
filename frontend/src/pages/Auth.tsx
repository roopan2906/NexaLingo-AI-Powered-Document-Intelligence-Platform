import { FormEvent, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { Logo } from "../components/Logo";
import { ErrorNote, Spinner } from "../components/ui";
import { useAuth } from "../context/AuthContext";
import { errorMessage } from "../services/api";

function Shell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 flex justify-center"><Logo /></div>
        <div className="card p-7 sm:p-8">
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">{title}</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>
          {children}
        </div>
        <p className="mt-6 text-center text-xs text-slate-400">AI-powered OCR, summaries, search and grounded chat for your documents.</p>
      </div>
    </div>
  );
}

export function Login() {
  const { login, user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation() as { state?: { from?: string } };
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await login(email.trim(), password);
      navigate(location.state?.from ?? "/", { replace: true });
    } catch (err) {
      setError(errorMessage(err, "Could not sign in."));
    } finally { setBusy(false); }
  };
  return (
    <Shell title="Welcome back" subtitle="Sign in to your NexaLingo workspace.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <ErrorNote message={error} />
        <div><label htmlFor="email" className="label">Email</label><input id="email" type="email" autoComplete="email" required className="input" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><label htmlFor="password" className="label">Password</label><input id="password" type="password" autoComplete="current-password" required className="input" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        <button className="btn-primary w-full" disabled={busy || !email || !password}>{busy && <Spinner className="h-4 w-4" />}Sign in</button>
      </form>
      <p className="mt-5 text-center text-sm text-slate-500">New to NexaLingo? <Link className="font-medium text-brand-700 hover:underline dark:text-brand-300" to="/register">Create an account</Link></p>
    </Shell>
  );
}

export function Register() {
  const { register, user } = useAuth();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password.length < 8 || !/\d/.test(password) || !/[A-Za-z]/.test(password)) {
      setError("Password must be at least 8 characters and include a letter and a digit.");
      return;
    }
    setBusy(true); setError(null);
    try {
      await register(email.trim(), name.trim(), password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(errorMessage(err, "Could not create the account."));
    } finally { setBusy(false); }
  };
  return (
    <Shell title="Create your account" subtitle="Your documents and analysis stay private to your account.">
      <form onSubmit={submit} className="space-y-4" noValidate>
        <ErrorNote message={error} />
        <div><label htmlFor="name" className="label">Full name</label><input id="name" autoComplete="name" required className="input" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div><label htmlFor="email" className="label">Email</label><input id="email" type="email" autoComplete="email" required className="input" value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><label htmlFor="password" className="label">Password</label><input id="password" type="password" autoComplete="new-password" required className="input" value={password} onChange={(e) => setPassword(e.target.value)} /><p className="mt-1 text-xs text-slate-400">At least 8 characters, with a letter and a digit.</p></div>
        <button className="btn-primary w-full" disabled={busy || !email || !password || !name}>{busy && <Spinner className="h-4 w-4" />}Create account</button>
      </form>
      <p className="mt-5 text-center text-sm text-slate-500">Already registered? <Link className="font-medium text-brand-700 hover:underline dark:text-brand-300" to="/login">Sign in</Link></p>
    </Shell>
  );
}
