import { useState } from "react";
const AVATAR_COLORS = [
  "#c4554d",
  "#d9730d",
  "#cb912f",
  "#448361",
  "#337ea9",
  "#9065b0",
  "#c14c8a",
  "#9f6b53",
];

export function personColor(id) {
  let hash = 0;
  for (const ch of String(id || ""))
    hash = (hash * 33 + ch.charCodeAt(0)) >>> 0;
  return AVATAR_COLORS[hash % AVATAR_COLORS.length];
}

export default function PersonAvatar({ member, size = 22 }) {
  const [failed, setFailed] = useState("");
  if (!member) {
    return (
      <span
        className="person-avatar empty"
        style={{ width: size, height: size }}
        aria-hidden="true"
      >
        <svg
          viewBox="0 0 24 24"
          width={Math.round(size * 0.62)}
          height={Math.round(size * 0.62)}
        >
          <circle
            cx="12"
            cy="8"
            r="3.2"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path
            d="M5.5 18.5c1.4-3 3.6-4.5 6.5-4.5s5.1 1.5 6.5 4.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      </span>
    );
  }
  const letter = (member.name || member.id || "?")
    .trim()
    .charAt(0)
    .toUpperCase();
  return (
    <span
      className="person-avatar"
      style={{
        width: size,
        height: size,
        background: personColor(member.id),
        fontSize: Math.round(size * 0.48),
      }}
      aria-hidden="true"
    >
      {member.avatar && failed !== member.avatar ? (
        <img
          alt=""
          src={`/api/avatars/${encodeURIComponent(member.id)}?v=${member.avatar}`}
          onError={() => setFailed(member.avatar)}
        />
      ) : (
        letter
      )}
    </span>
  );
}
