import { createServerClient } from "@insforge/sdk/ssr";
import { cookies } from "next/headers";

export async function createInsForgeServerClient() {
  return createServerClient({ cookies: await cookies() });
}

/** The signed-in user (id + email), or null. Used to protect pages. */
export async function getSignedInUser() {
  const insforge = await createInsForgeServerClient();
  const { data } = await insforge.auth.getCurrentUser();
  const user = data?.user;
  return user ? { id: user.id, email: user.email ?? "" } : null;
}
