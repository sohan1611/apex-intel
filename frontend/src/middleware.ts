import { withAuth } from "next-auth/middleware";

export default withAuth({
  callbacks: {
    authorized: ({ token, req }) => {
      if (req.nextUrl.pathname.startsWith("/admin")) {
        return Boolean(token?.backendUser?.is_admin);
      }

      return Boolean(token);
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
    "/reports",
    "/report/:path*",
    "/analysis/:path*",
    "/admin/:path*",
  ],
};
