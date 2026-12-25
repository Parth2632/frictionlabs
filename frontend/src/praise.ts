/** What Pip says once, when a test you watched finishes. It says what you gained rather than
    just "great job", and never that a site is fine. */
export function praise(found: number, quick = false): string {
  if (found === 0) {
    return 'Test done, nicely set up. I found nothing this time, which is not proof there is nothing. Another task or kind of visitor may turn something up.'
  }
  const things = found === 1 ? '1 thing' : `${found} things`
  return `Nice work running that test. You now have ${things} to check that you did not have before. Compare each with ${quick ? 'your own page' : 'its screenshot'}, because this tool can be wrong.`
}
