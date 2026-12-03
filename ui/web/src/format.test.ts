import { expect, test } from "vitest";

import { entryInHash, parseTags, readingMinutes, shortDate } from "./format";

test("tags are trimmed, lower case and unique", () => {
  expect(parseTags(" UPI, upi ,, Banking ")).toEqual(["upi", "banking"]);
});

test("a short text still takes a minute", () => {
  expect(readingMinutes("hello")).toBe(1);
  expect(readingMinutes("word ".repeat(660))).toBe(3);
});

test("only entry links open an entry", () => {
  const id = "0b7c1f0e-1111-4222-8333-944445555666";
  expect(entryInHash(`#/entry/${id}`)).toBe(id);
  expect(entryInHash("#/other")).toBe("");
});

test("PostgreSQL times are read in every browser", () => {
  expect(shortDate("2026-12-03 10:00:00.5+00")).not.toBe("Invalid Date");
  expect(shortDate("2026-12-03 10:00:00.5+05:30")).not.toBe("Invalid Date");
});
