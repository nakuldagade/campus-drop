import { isAllowedCollegeEmail, safeNext } from "./domain";

describe("college email rule", () => {
  it.each(["student@svkmmumbai.onmicrosoft.com", "  Student@SVKMMUMBAI.onmicrosoft.com "])(
    "accepts %s",
    (e) => expect(isAllowedCollegeEmail(e)).toBe(true),
  );

  it.each([
    "student@gmail.com",
    "student@sub.svkmmumbai.onmicrosoft.com",
    "student@svkmmumbai.onmicrosoft.com.evil.com",
    "student@evilsvkmmumbai.onmicrosoft.com",
    "svkmmumbai.onmicrosoft.com",
    "",
  ])("rejects %s", (e) => expect(isAllowedCollegeEmail(e)).toBe(false));
});

describe("safeNext", () => {
  it("keeps relative app paths only", () => {
    expect(safeNext("/profile")).toBe("/profile");
    expect(safeNext("/profile?swiggy=connected")).toBe("/profile?swiggy=connected");
    expect(safeNext("//evil.com")).toBe("/app");
    expect(safeNext("/\\evil.com")).toBe("/app");
    expect(safeNext("/a?next=https://evil.com")).toBe("/app");
    expect(safeNext("https://evil.com")).toBe("/app");
    expect(safeNext(null, "/x")).toBe("/x");
  });
});
