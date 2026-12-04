// Fixture for tw.py lint. Technique adapted from github/awesome-copilot instructions/qa-engineering-best-practices.instructions.md (MIT)
test('check', () => {
  expect(load()).toBeTruthy();
});

it('returns 404 when the product id does not exist', async () => {
  await page.waitForTimeout(500);
  expect(res.status).toBe(404);
});
