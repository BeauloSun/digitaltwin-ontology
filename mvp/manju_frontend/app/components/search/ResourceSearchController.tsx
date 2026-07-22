"use client";

import type { ReactNode } from "react";
import {
  useResourceSearch,
  type ResourceSearchControllerState,
  type UseResourceSearchOptions,
} from "./useResourceSearch";

export interface ResourceSearchControllerProps extends UseResourceSearchOptions {
  children: (state: ResourceSearchControllerState) => ReactNode;
}

export function ResourceSearchController({
  children,
  ...options
}: ResourceSearchControllerProps) {
  return children(useResourceSearch(options));
}
