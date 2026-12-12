import { expect, it } from "vitest";
import { formatGroups, isEquivalenceSettings, parseGroups } from "./equivalenceApi";

it("reads one group per line and refuses a line the server would refuse", () => {
  expect(parseGroups("move = 搬\n\n  Berlin=柏林  \r\n")).toEqual([{ terms: ["move", "搬"] }, { terms: ["Berlin", "柏林"] }]);
  expect(parseGroups("")).toEqual([]);
  expect(parseGroups("e-mail = O'Brien = Café")).toEqual([{ terms: ["e-mail", "O'Brien", "Café"] }]);
  // Full-width letters are normalized as the server does.
  expect(parseGroups("ｍｏｖｅ = 搬")).toEqual([{ terms: ["move", "搬"] }]);
  for (const bad of ["move", "move = ", "move = Move", "C++ = Cpp", "I/O = io", "x".repeat(61) + " = y", Array(9).fill(0).map((_, i) => `w${i}`).join(" = ")]) {
    expect(parseGroups(bad)).toBeNull();
  }
  expect(parseGroups(Array(201).fill("a = b").join("\n"))).toBeNull();
});

it("formats groups back to the same text and checks the server's answer", () => {
  const groups = [{ terms: ["move", "搬"] }, { terms: ["launch", "上线"] }];
  expect(parseGroups(formatGroups(groups))).toEqual(groups);
  expect(isEquivalenceSettings({ revision: 2, policy: { groups } })).toBe(true);
  expect(isEquivalenceSettings({ revision: 0, policy: { groups } })).toBe(false);
  expect(isEquivalenceSettings({ revision: 1, policy: { groups: [{ terms: ["only"] }] } })).toBe(false);
  expect(isEquivalenceSettings({ revision: 1, policy: { groups: [{ terms: ["a", "b"], extra: 1 }] } })).toBe(false);
});
