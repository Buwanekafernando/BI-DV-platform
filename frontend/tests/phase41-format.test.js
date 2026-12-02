import test from "node:test";
import assert from "node:assert/strict";
import { formatProfileNumber, formatProfileScore, profileScoreWidth } from "../src/utils/profileFormat.js";

test("profile metrics never render NaN or infinite values", () => {
  assert.equal(formatProfileNumber(null), "Not available");
  assert.equal(formatProfileNumber("82/100"), "Not available");
  assert.equal(formatProfileNumber(Number.NaN), "Not available");
  assert.equal(formatProfileNumber(Number.POSITIVE_INFINITY), "Not available");
  assert.equal(formatProfileNumber(1200), "1,200");
});

test("profile quality scores and meters are bounded", () => {
  assert.equal(formatProfileScore(82), "82/100");
  assert.equal(formatProfileScore(null), "Not available");
  assert.equal(formatProfileScore(101), "Not available");
  assert.equal(profileScoreWidth(-2), "0%");
  assert.equal(profileScoreWidth(82), "82%");
  assert.equal(profileScoreWidth(120), "100%");
});
