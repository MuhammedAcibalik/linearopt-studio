import { z } from "zod";

export const clerkConfigSchema = z.object({
  enabled: z.boolean(),
  publishable_key: z.string().default(""),
  proxy_url: z.string().nullable().optional(),
  environment: z.string().nullable().optional(),
});

export const meResponseSchema = z.object({
  user: z.object({
    user_id: z.string(),
    email: z.string(),
    name: z.string().nullable(),
    platform_role: z.string().nullable(),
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
