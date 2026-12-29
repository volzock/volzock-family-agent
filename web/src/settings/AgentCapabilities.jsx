import { useEffect, useState } from "react";
import { api } from "../api";
import { Panel } from "../ui/Ui";
import { tool } from "../chat/RunCards";

const statuses = {
  error: "Ошибка подключения",
  available: "Доступно",
  ask: "Нужно подтверждение",
  conditional: "Подтверждение зависит от действия",
  disabled: "Отключено или недоступно",
};

export default function AgentCapabilities({ agent, webSearch, close }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api.agentAvailability(agent.id, webSearch)
      .then((result) => { if (active) setData(result); })
      .catch(() => { if (active) setError("Не удалось проверить инструменты."); });
    return () => { active = false; };
  }, [agent.id, webSearch]);

  return (
    <Panel title={"Возможности · " + agent.id} close={close}>
      <div className="capabilities">
        <p>{agent.description}</p>
        {!data && <p role="status">{error || "Проверяю доступ к инструментам…"}</p>}
        {data && <>
          <h3>Может поручить</h3>
          <p>{Object.entries(data.delegates).map(([id, effect]) =>
            "@" + id + (effect === "ask" ? " (с подтверждением)" : "")
          ).join(", ") || "Делегирование недоступно"}</p>
          <h3>Что умеет сам</h3>
          {Object.entries(statuses).map(([state, label]) => {
            const names = Object.keys(data.tools).filter((name) => data.tools[name] === state);
            if (!names.length) return null;
            return (
              <details key={state} open={state !== "disabled"}>
                <summary>{label} · {names.length}</summary>
                <ul>
                  {names.map((name) => (
                    <li key={name}>
                      {tool(name)[0]}
                      {name.startsWith("mcp.") && <small>{name}</small>}
                    </li>
                  ))}
                </ul>
              </details>
            );
          })}
          <p>Права на конкретные файлы и записи проверяются при обращении.</p>
        </>}
      </div>
    </Panel>
  );
}
