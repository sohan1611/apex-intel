import "next-auth";
import "next-auth/jwt";

declare module "next-auth" {
  interface Session {
    accessToken?: string;
    error?: string;
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    backendAccessToken?: string;
    backendAuthError?: string;
    backendUser?: {
      id?: string;
      email?: string;
      name?: string;
      is_admin?: boolean;
    };
  }
}
