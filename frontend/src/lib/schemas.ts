import * as z from "zod/mini";

export const clerkConfigSchema = z.object({
  enabled: z.boolean(),
  publishable_key: z._default(z.string(), ""),
  proxy_url: z.optional(z.nullable(z.string())),
  environment: z.optional(z.nullable(z.string())),
});

export const meResponseSchema = z.object({
  user: z.object({
    user_id: z.string(),
    email: z.string(),
    name: z.nullable(z.string()),
    platform_role: z.nullable(z.string()),
    personal_org_id: z.string(),
  }),
  workspaces: z.array(
    z.object({
      org_id: z.string(),
      role: z.string(),
      name: z.string(),
      kind: z.enum(["personal", "organization"]),
      plan: z.enum(["personal", "professional", "business", "enterprise"]),
    }),
  ),
});
