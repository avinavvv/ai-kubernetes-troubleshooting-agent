import { redirect } from "next/navigation";

import Dashboard from "@/components/Dashboard";
import { getSignedInUser } from "@/lib/insforge/server";

export const dynamic = "force-dynamic";

// Protected: only signed-in users see the dashboard.
export default async function HomePage() {
  const user = await getSignedInUser();
  if (!user) redirect("/login");
  return <Dashboard user={user} />;
}
