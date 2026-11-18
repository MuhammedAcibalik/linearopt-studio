import { expect, test } from "vitest";
import { meResponseSchema } from "./schemas";

test("a Clerk identity without a display name can initialize its workspace", () => {
  expect(meResponseSchema.safeParse({
    user: {
      user_id: "synthetic-user",
      email: "synthetic@example.com",
      name: null,
      platform_role: null,
      personal_org_id: "personal-workspace",
    },
    workspaces: [{
      org_id: "personal-workspace",
      role: "owner",
      kind: "personal",
      name: "Personal",
      plan: "personal",
    }],
  }).success).toBe(true);
});
