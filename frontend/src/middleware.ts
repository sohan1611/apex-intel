import { withAuth } from "next-auth/middleware";

export default withAuth({
  callbacks: {
    authorized: ({ token, req }) => {
      if (req.nextUrl.pathname.startsWith("/admin")) {
        return Boolean(token?.backendUser?.is_admin);
      }

      // A token whose Google-to-backend exchange failed carries no backend
      // access token; treat it as signed out so the user is sent to /login.
      return Boolean(token?.backendAccessToken);
    },
  },
  pages: {
    signIn: "/login",
  },
});

export const config = {
  matcher: [
    "/dashboard",
    "/analyze",
    "/reports/:path*",
    "/report/:path*",
    "/analysis/:path*",
    "/admin/:path*",
  ],
};
