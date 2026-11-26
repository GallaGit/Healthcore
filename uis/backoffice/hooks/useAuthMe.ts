"use client";

import { useEffect, useState } from "react";
import { fetchCurrentUser } from "@/lib/services/authApi";
import type { AuthMeResponse } from "@/types/auth";

let cached: AuthMeResponse | null = null;
let inflight: Promise<AuthMeResponse> | null = null;

function loadAuthMe(): Promise<AuthMeResponse> {
  if (cached) {
    return Promise.resolve(cached);
  }
  if (!inflight) {
    inflight = fetchCurrentUser()
      .then((data) => {
        cached = data;
        return data;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

/** Session projection for nav gating (role + department). Soft-fails to null. */
export function useAuthMe(): AuthMeResponse | null {
  const [me, setMe] = useState<AuthMeResponse | null>(cached);

  useEffect(() => {
    let cancelled = false;
    loadAuthMe()
      .then((data) => {
        if (!cancelled) {
          setMe(data);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setMe(null);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return me;
}
