import { createRefreshAuthRouter } from "@insforge/sdk/ssr";

// The browser client calls this to get a new access token. The refresh token stays in an httpOnly cookie.
export const { POST } = createRefreshAuthRouter();
