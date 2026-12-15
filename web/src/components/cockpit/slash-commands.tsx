// Only a leading "/" with no space yet is a command; a path in the middle of a sentence is not.
export function commandQuery(text: string): string | null {
  return /^\/\S*$/.test(text) ? text.slice(1).toLowerCase() : null
}

export function matchCommands(commands: string[], query: string): string[] {
  const starts = commands.filter((c) => c.toLowerCase().startsWith(query))
  const contains = commands.filter((c) => !c.toLowerCase().startsWith(query) && c.toLowerCase().includes(query))
  return [...starts, ...contains]
}

export function SlashCommands({
  matches,
  active,
  onPick,
}: {
  matches: string[]
  active: number
  onPick: (command: string) => void
}) {
  return (
    // 4.5 rows tall: the half row shows there is more.
    <ul aria-label="Comandos" className="max-h-[198px] w-full divide-y overflow-y-auto rounded-md border bg-card">
      {matches.length === 0 ? (
        <li className="flex min-h-11 items-center px-3 text-sm text-muted-foreground">Nenhum comando com esse nome</li>
      ) : (
        matches.map((command, index) => (
          <li key={command}>
            <button
              type="button"
              aria-current={index === active || undefined}
              ref={(el) => {
                if (index === active) el?.scrollIntoView({ block: "nearest" })
              }}
              // Keeps the keyboard open: the textarea must not lose focus.
              onPointerDown={(event) => event.preventDefault()}
              onClick={() => onPick(command)}
              className="flex min-h-11 w-full items-center px-3 text-left text-sm hover:bg-accent focus-visible:bg-accent focus-visible:outline-none aria-current:bg-accent"
            >
              /{command}
            </button>
          </li>
        ))
      )}
    </ul>
  )
}
