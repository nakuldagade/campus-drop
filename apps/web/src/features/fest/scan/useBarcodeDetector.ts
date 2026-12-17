/** Camera scanning with the browser's own BarcodeDetector. No scanning library. */
import { useEffect, useRef, useState } from "react";

interface Detector {
  detect(source: HTMLVideoElement): Promise<{ rawValue: string }[]>;
}
type DetectorCtor = new (options: { formats: string[] }) => Detector;

const ctor = () => (window as unknown as { BarcodeDetector?: DetectorCtor }).BarcodeDetector;

export const cameraScanSupported = () =>
  Boolean(ctor()) && Boolean(navigator.mediaDevices?.getUserMedia);

const SAME_CODE_MS = 5_000;

export function useBarcodeDetector(onCode: (value: string) => void) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [active, setActive] = useState(false);
  const [denied, setDenied] = useState(false);
  const handler = useRef(onCode);
  useEffect(() => {
    handler.current = onCode;
  }, [onCode]);

  useEffect(() => {
    const Ctor = ctor();
    if (!active || !Ctor) return;
    let stopped = false;
    let stream: MediaStream | null = null;
    let timer: number | undefined;
    let busy = false;
    let last = { value: "", at: 0 };
    void (async () => {
      try {
        const detector = new Ctor({ formats: ["qr_code"] });
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" },
        });
        const video = videoRef.current;
        if (stopped || !video) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        video.srcObject = stream;
        await video.play();
        timer = window.setInterval(async () => {
          if (busy) return;
          busy = true;
          try {
            const value = (await detector.detect(video))[0]?.rawValue;
            if (value && (value !== last.value || Date.now() - last.at > SAME_CODE_MS)) {
              last = { value, at: Date.now() };
              handler.current(value);
            }
          } catch {
            // A frame that can't be read is skipped.
          } finally {
            busy = false;
          }
        }, 400);
      } catch {
        if (!stopped) {
          setDenied(true);
          setActive(false);
        }
      }
    })();
    return () => {
      stopped = true;
      window.clearInterval(timer);
      stream?.getTracks().forEach((t) => t.stop());
    };
  }, [active]);

  return {
    videoRef,
    active,
    denied,
    toggle: () => {
      setDenied(false);
      setActive((a) => !a);
    },
  };
}
