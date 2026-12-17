import { useState, type FormEvent } from "react";
import { InlineError } from "@/components/InlineError";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { isApiError } from "@/lib/api";
import { useOnline } from "@/lib/hooks";
import { useChat } from "./api";
import { errorCopy } from "./domain";

interface Props {
  planId: string | undefined;
  turnsUsedUp: boolean;
  onUseForm: () => void;
  onError: (e: unknown) => void;
}

export function ChatPanel({ planId, turnsUsedUp, onUseForm, onError }: Props) {
  const chat = useChat();
  const online = useOnline();
  const [text, setText] = useState("");
  const [log, setLog] = useState<{ you: string; reply: string }[]>([]);
  const unavailable = isApiError(chat.error) && chat.error.slug === "copilot-unavailable";

  function send(e: FormEvent) {
    e.preventDefault();
    const message = text.trim();
    if (!message || chat.isPending || turnsUsedUp) return;
    chat.mutate(
      { message, planId },
      {
        onSuccess: (out) => {
          setLog((l) => [...l, { you: message, reply: out.reply }]);
          setText("");
        },
        onError,
      },
    );
  }

  return (
    <Card className="space-y-3">
      <h2 className="text-lg text-ink">Ask the Copilot</h2>
      <ul aria-live="polite" aria-label="Chat" className="space-y-2 empty:hidden">
        {log.map((m, i) => (
          <li key={i} className="space-y-1 text-sm text-ink">
            <p className="ml-6 bg-brand-50 p-2">
              <span className="sr-only">You: </span>
              {m.you}
            </p>
            <p className="mr-6 border border-line p-2">
              <span className="sr-only">Copilot: </span>
              {m.reply}
            </p>
          </li>
        ))}
      </ul>
      {unavailable ? (
        <div role="alert" className="space-y-2 border border-line bg-brand-50 p-3 text-sm text-ink">
          <p>The chat assistant is unavailable right now. The plan form still works.</p>
          <Button variant="secondary" onClick={onUseForm}>
            Use the form
          </Button>
        </div>
      ) : (
        <InlineError error={chat.error} override={errorCopy(chat.error)} />
      )}
      <form onSubmit={send} className="space-y-2">
        <Field
          label="Message"
          value={text}
          maxLength={500}
          autoComplete="off"
          hint="For example: make Tuesday cheaper. Leave out personal details."
          onChange={(e) => setText(e.target.value)}
        />
        <Button
          type="submit"
          block
          variant="secondary"
          disabled={!online || turnsUsedUp || chat.isPending || !text.trim()}
        >
          {chat.isPending ? "Thinking..." : "Send"}
        </Button>
      </form>
    </Card>
  );
}
