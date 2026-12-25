/** For an address that leads nowhere: say so, and offer the way back. */
export default function NotFound({ message = 'There is nothing at this address.' }: { message?: string }) {
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-bold">Not found</h1>
      <p className="text-slate-600">{message}</p>
      <a href="#/" className="inline-block text-sm text-indigo-600 hover:underline">← Start a new test</a>
    </div>
  )
}
