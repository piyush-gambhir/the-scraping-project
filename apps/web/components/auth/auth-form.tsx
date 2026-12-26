"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth/AuthContext";

type Method = "password" | "magic" | "otp" | "reset";

const SUBMIT: Record<Method, string> = {
  password: "Continue",
  magic: "Email me a link",
  otp: "Email me a code",
  reset: "Email me a reset link",
};

export function AuthForm({
  title,
  flow,
  method,
}: {
  title: string;
  flow: "login" | "signup";
  method: Method;
}) {
  const { login } = useAuth();
  const router = useRouter();
  const [message, setMessage] = useState("");

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (method !== "password") {
      setMessage("Email is not set up yet, so nothing was sent.");
      return;
    }
    login(String(new FormData(event.currentTarget).get("email")).trim());
    router.push("/scraping");
  };

  const others = (["password", "magic", "otp"] as const).filter(
    (item) => item !== method,
  );

  return (
    <>
      <h1 className="text-3xl font-semibold tracking-[-0.03em]">{title}</h1>
      <p className="mt-3 rounded-lg bg-warning-soft px-4 py-3 text-[0.9375rem] text-warning">
        Accounts are a preview. No account is created, and the dashboard is open
        without signing in.
      </p>
      <form onSubmit={onSubmit} className="mt-6 space-y-4">
        <div>
          <label htmlFor="email" className="field-label">
            Email
          </label>
          <input
            id="email"
            name="email"
            type="email"
            autoComplete="email"
            required
            className="field"
          />
        </div>
        {method === "password" ? (
          <div>
            <label htmlFor="password" className="field-label">
              Password
            </label>
            <input
              id="password"
              type="password"
              autoComplete={
                flow === "login" ? "current-password" : "new-password"
              }
              className="field"
            />
          </div>
        ) : null}
        <button type="submit" className="btn btn-primary h-11 w-full">
          {SUBMIT[method]}
        </button>
        <p role="status" className="text-sm text-muted-foreground">
          {message}
        </p>
      </form>
      <ul className="space-y-2 pt-3 text-[0.9375rem]">
        {others.map((item) => (
          <li key={item}>
            <Link
              href={`/${flow}${item === "password" ? "" : `/${item}`}`}
              className="focus-ring rounded-sm underline decoration-border-strong underline-offset-4 hover:decoration-current"
            >
              {item === "password"
                ? "Use a password"
                : item === "magic"
                  ? "Use an email link"
                  : "Use a one-time code"}
            </Link>
          </li>
        ))}
        {flow === "login" && method === "password" ? (
          <li>
            <Link
              href="/forgot-password"
              className="focus-ring rounded-sm underline decoration-border-strong underline-offset-4 hover:decoration-current"
            >
              Reset your password
            </Link>
          </li>
        ) : null}
      </ul>
    </>
  );
}
