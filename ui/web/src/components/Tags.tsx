/** Topics as quiet pills; past `limit`, a count of the rest. */
export function Tags({ tags, limit = tags.length }: { tags: string[]; limit?: number }) {
  if (!tags.length) return null;
  return (
    <p className="le-tags">
      {tags.slice(0, limit).map((tag) => (
        <span className="lv-tag lv-tag-quiet" key={tag}>{tag}</span>
      ))}
      {tags.length > limit && <span className="lv-tag lv-tag-more">+{tags.length - limit}</span>}
    </p>
  );
}
