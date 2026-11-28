// The display name of a curriculum topic, e.g. "tools-and-mcp" -> "Tools And Mcp".
export function topicLabel(topicId: string): string {
  return topicId
    .split("-")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}
