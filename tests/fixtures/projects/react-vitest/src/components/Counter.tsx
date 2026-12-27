import { useState } from "react";
import { pluralize } from "../format";

export function Counter({ start = 0 }: { start?: number }) {
  const [count, setCount] = useState(start);
  return (
    <div>
      <p>{pluralize(count, "click")}</p>
      <button onClick={() => setCount(count + 1)}>Add</button>
    </div>
  );
}
