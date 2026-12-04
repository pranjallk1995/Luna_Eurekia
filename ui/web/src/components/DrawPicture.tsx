import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import { DRAWING_POLL_MS, drawingFinished, drawingStage, drawings } from "../drawings";
import { focusOnMount } from "../focus";
import { messageOf } from "../lib";
import { Dialog } from "./Dialog";
import { useToast } from "./Toasts";

/**
 * Draw an entry's picture with Luna Sentia's image model, on this machine: in the background (a few minutes), in the
 * look every entry's picture shares, then stored in Luna Visia and shown on the entry.
 */
export function DrawPicture({ entryId, title, hasPicture }: { entryId: string; title: string; hasPicture: boolean }) {
  const toast = useToast();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [drawing, setDrawing] = useState<{ id: string; status: string } | null>(null);
  const availability = useQuery({ queryKey: ["drawing-availability"], queryFn: drawings.availability, enabled: open, staleTime: 30_000 });
  // A check that failed (an older backend without drawings, or one that is restarting) says so, not "Checking" forever.
  const check = availability.isError
    ? { available: false, reason: "Luna could not check its image model; reload the page, or try again in a minute." }
    : availability.data;

  const start = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const details = String(new FormData(event.currentTarget).get("details") ?? "").trim();
    setOpen(false);
    try {
      const started = await drawings.start(entryId, details);
      setDrawing({ id: started.id, status: started.status });
      toast("Luna's image model is drawing the picture; it takes a few minutes and you can keep reading");
    } catch (failure) {
      toast(messageOf(failure, "The picture could not be drawn."));
    }
  };

  // Follow the drawing until the picture is on the entry or it fails.
  useEffect(() => {
    if (!drawing) return;
    const timer = window.setInterval(async () => {
      try {
        const state = await drawings.get(drawing.id);
        if (!drawingFinished(state.status)) {
          setDrawing({ id: drawing.id, status: state.status });
          return;
        }
        setDrawing(null);
        if (state.status === "done") {
          toast(`${title} has the picture Luna drew, saved in Luna Visia`);
          void client.invalidateQueries();
        } else {
          toast(state.error || "The picture could not be drawn.");
        }
      } catch (failure) {
        setDrawing(null);
        toast(messageOf(failure, "Lost track of the picture; it may still appear once drawn."));
      }
    }, DRAWING_POLL_MS);
    return () => window.clearInterval(timer);
  }, [drawing?.id, title, client, toast]);

  const label = drawing ? `Luna is ${drawingStage(drawing.status)} the picture` : hasPicture ? "Draw a new picture" : "Draw a picture";

  return (
    <>
      <button className="lv-icon-button" type="button" aria-label={label} title={label} disabled={drawing !== null}
        aria-busy={drawing !== null} onClick={() => setOpen(true)}>
        {drawing ? <span className="lv-busy-dot" /> : <Sparkles size={17} />}
      </button>
      {open && (
        <Dialog title={hasPicture ? "Draw a new picture" : "Draw a picture"} onClose={() => setOpen(false)}>
          <form className="lv-form" onSubmit={start}>
            <p className="le-draw-note">
              Luna's own image model draws it on this machine, in a few minutes, in the look every entry's picture
              shares. It is saved in Luna Visia{hasPicture ? " and replaces the current picture" : ""}.
            </p>
            <label className="lv-field">
              The scene it should show (optional)
              <input className="lv-input" name="details" maxLength={300} ref={focusOnMount}
                placeholder="Otherwise one that stands for the entry's title and summary" />
            </label>
            {check && !check.available && <p className="lv-alert lv-alert-error">{check.reason}</p>}
            <button className="lv-button lv-button-primary" type="submit" disabled={!check?.available}>
              <Sparkles size={16} /> {check ? "Draw it" : "Checking the image model…"}
            </button>
          </form>
        </Dialog>
      )}
    </>
  );
}
