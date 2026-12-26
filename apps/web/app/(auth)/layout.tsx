import Link from "next/link";
import type { ReactNode } from "react";

import { AuthProvider } from "@/components/auth/AuthContext";
import { Wordmark } from "@/components/wordmark";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <AuthProvider>
      <header className="site-container flex h-16 items-center">
        <Link href="/" className="focus-ring rounded-md">
          <Wordmark />
        </Link>
      </header>
      <main className="mx-auto w-full max-w-sm flex-1 px-4 pt-[12vh] pb-24">
        {children}
      </main>
    </AuthProvider>
  );
}
