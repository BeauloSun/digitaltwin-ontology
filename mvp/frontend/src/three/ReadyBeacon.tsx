import { useRef } from 'react';
import { useFrame } from '@react-three/fiber';
import { useProgress } from '@react-three/drei';
import { signalViewReady } from '../transition/ViewTransition';

/* Drop inside a <Canvas>: fires signalViewReady() on the first rendered frame
   that has no pending asset loads — i.e. "this 3D view is actually on screen".
   The view-switch curtain holds its veil until it hears this (capped), so heavy
   scenes finish building behind the cover instead of freezing the unveil. */
export function ReadyBeacon() {
  const { active } = useProgress();
  const sent = useRef(false);
  useFrame(() => {
    if (!sent.current && !active) {
      sent.current = true;
      signalViewReady();
    }
  });
  return null;
}
