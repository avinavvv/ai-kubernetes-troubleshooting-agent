import { redirect } from "next/navigation";

import LoginForm from "@/components/LoginForm";
import { getSignedInUser } from "@/lib/insforge/server";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  if (await getSignedInUser()) redirect("/");
  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <LoginForm />
    </main>
  );
}
