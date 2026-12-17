export const CONCEPT_TEXT =
  "Concept by Team INNOVENTORS for Swiggy Food for Thought 2.0. Not an official Swiggy app.";

/** Persistent on every screen. Never conditionally rendered. */
export function ConceptBanner() {
  return (
    <div
      role="note"
      aria-label="Concept notice"
      className="bg-banner px-4 py-1.5 text-center text-xs font-medium leading-4 text-white"
    >
      {CONCEPT_TEXT}
    </div>
  );
}
