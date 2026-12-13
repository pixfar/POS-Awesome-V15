import {
	buildPosAppRecoveryLocation,
	getPosAppBasePath,
} from "../../loader-utils";
const CHUNK_RELOAD_KEY = "posa_chunk_reload_once";
const CHUNK_CACHE_RECOVERY_KEY = "posa_chunk_cache_recovery_once";
const CHUNK_RECOVERY_IN_PROGRESS_KEY = "posa_chunk_recovery_in_progress";
const CHUNK_RECOVERY_TERMINAL_KEY = "posa_chunk_recovery_terminal";
const LOADER_RECOVERY_KEY = "posa_loader_chunk_recovery_once";
const CHUNK_RECOVERY_STABLE_DELAY_MS = 3000;
const CHUNK_RELOAD_PARAM = "_posa_chunk_reload";
const CHUNK_CACHE_RECOVERY_PARAM = "_posa_chunk_cache_recovery";

function normalizeErrorText(error: unknown): string {
	const message =
		error instanceof Error
			? error.message
			: typeof error === "string"
				? error
				: String(error || "");
	return message.trim().toLowerCase();
}

export function isDynamicImportFailure(error: unknown): boolean {
	const message = normalizeErrorText(error);
	return (
		message.includes("failed to fetch dynamically imported module") ||
		message.includes("loading chunk") ||
		message.includes("chunkloaderror") ||
		message.includes("importing a module script failed") ||
		(message.includes("requested module") &&
			message.includes("does not provide an export named"))
	);
}

function resetRecoveryState() {
	if (typeof window === "undefined" || !window.sessionStorage) {
		return;
	}
	window.sessionStorage.removeItem(CHUNK_RELOAD_KEY);
	window.sessionStorage.removeItem(CHUNK_CACHE_RECOVERY_KEY);
	window.sessionStorage.removeItem(CHUNK_RECOVERY_IN_PROGRESS_KEY);
	window.sessionStorage.removeItem(CHUNK_RECOVERY_TERMINAL_KEY);
	window.sessionStorage.removeItem(LOADER_RECOVERY_KEY);
}

export function clearChunkRecoveryState() {
	if (typeof window === "undefined" || !window.sessionStorage) {
		return;
	}
	window.sessionStorage.removeItem(CHUNK_RECOVERY_IN_PROGRESS_KEY);
}

// Called ~3s after a route has rendered without a chunk-load failure -- a
// stable boot is the right signal to give the recovery budget a full reset
// (reload-once, cache-clear-once, AND the terminal give-up flag), not just
// the in-progress guard clearChunkRecoveryState() clears at mount time.
// Before this, once a tab burned through both automatic-recovery attempts
// once (e.g. an earlier stale-chunk incident right after a deploy), every
// later chunk failure in that same tab -- even an unrelated, one-off one --
// silently hit the terminal guard and no-op'ed with no reload and no
// visible error, leaving the page blank until a manual hard refresh.
export function scheduleChunkRecoveryStateReset() {
	scheduleAfterStableBoot(() => {
		resetRecoveryState();
	});
}

export function scheduleAfterStableBoot(task: () => void | Promise<void>) {
	if (typeof window === "undefined") {
		return;
	}

	window.setTimeout(() => {
		void Promise.resolve(task()).catch((error) => {
			console.warn("Chunk recovery: stable boot task failed", error);
		});
	}, CHUNK_RECOVERY_STABLE_DELAY_MS);
}

export function buildChunkRecoveryLocation(
	locationLike: { pathname?: string; search?: string; hash?: string } | null | undefined,
	param: string,
	token: string | number = Date.now(),
) {
	return buildPosAppRecoveryLocation(
		locationLike,
		param,
		token,
		getPosAppBasePath(locationLike?.pathname || ""),
	);
}

function redirectToPosApp(param: string) {
	if (typeof window === "undefined" || !window.location) {
		return false;
	}
	window.location.replace(
		buildChunkRecoveryLocation(window.location, param, Date.now()),
	);
	return true;
}

function hasRecoveryParam(param: string) {
	if (typeof window === "undefined" || !window.location) {
		return false;
	}

	return new URLSearchParams(window.location.search || "").has(param);
}

async function clearServiceWorkersAndCaches() {
	if (typeof window === "undefined") {
		return;
	}

	try {
		if (
			typeof navigator !== "undefined" &&
			"serviceWorker" in navigator &&
			typeof navigator.serviceWorker.getRegistrations === "function"
		) {
			const registrations = await navigator.serviceWorker.getRegistrations();
			await Promise.all(
				registrations.map(async (registration) => {
					try {
						registration.active?.postMessage({
							type: "CLIENT_FORCE_UNREGISTER",
						});
					} catch {
						// Service worker messaging is best-effort before unregister.
					}
					try {
						registration.waiting?.postMessage({
							type: "CLIENT_FORCE_UNREGISTER",
						});
					} catch {
						// Service worker messaging is best-effort before unregister.
					}
					try {
						registration.installing?.postMessage({
							type: "CLIENT_FORCE_UNREGISTER",
						});
					} catch {
						// Service worker messaging is best-effort before unregister.
					}
					await registration.unregister();
				}),
			);
		}
	} catch (err) {
		console.warn("Chunk recovery: failed to cleanup service workers", err);
	}

	try {
		if (typeof caches !== "undefined") {
			const cacheKeys = await caches.keys();
			await Promise.all(cacheKeys.map((key) => caches.delete(key)));
		}
	} catch (err) {
		console.warn("Chunk recovery: failed to cleanup Cache API", err);
	}

	try {
		window.localStorage?.removeItem("posawesome_version");
		window.localStorage?.removeItem("posawesome_update_dismissed");
		window.localStorage?.removeItem("posawesome_update_last_check");
		window.sessionStorage?.removeItem("posawesome_update_snooze_until");
	} catch (err) {
		console.warn("Chunk recovery: failed to cleanup update keys", err);
	}
}

export async function recoverFromChunkLoadError(
	error: unknown,
	source = "runtime",
): Promise<boolean> {
	if (!isDynamicImportFailure(error)) {
		return false;
	}

	if (typeof window === "undefined" || !window.sessionStorage) {
		return false;
	}

	const urlAlreadyRetried = hasRecoveryParam(CHUNK_RELOAD_PARAM);
	const urlAlreadyRecovered = hasRecoveryParam(CHUNK_CACHE_RECOVERY_PARAM);
	if (
		urlAlreadyRecovered ||
		window.sessionStorage.getItem(CHUNK_RECOVERY_TERMINAL_KEY) === "1"
	) {
		window.sessionStorage.setItem(CHUNK_RECOVERY_TERMINAL_KEY, "1");
		window.sessionStorage.removeItem(CHUNK_RECOVERY_IN_PROGRESS_KEY);
		return false;
	}

	if (
		window.sessionStorage.getItem(CHUNK_RECOVERY_IN_PROGRESS_KEY) === "1"
	) {
		return true;
	}

	window.sessionStorage.setItem(CHUNK_RECOVERY_IN_PROGRESS_KEY, "1");

	const alreadyRetried =
		urlAlreadyRetried ||
		window.sessionStorage.getItem(CHUNK_RELOAD_KEY) === "1";
	if (!alreadyRetried) {
		window.sessionStorage.setItem(CHUNK_RELOAD_KEY, "1");
		console.warn("Chunk recovery: reloading POS app after chunk failure", {
			source,
			error,
		});
		return redirectToPosApp(CHUNK_RELOAD_PARAM);
	}

	const alreadyRecovered =
		urlAlreadyRecovered ||
		window.sessionStorage.getItem(CHUNK_CACHE_RECOVERY_KEY) === "1";
	if (!alreadyRecovered) {
		window.sessionStorage.setItem(CHUNK_CACHE_RECOVERY_KEY, "1");
		console.warn(
			"Chunk recovery: clearing SW/cache after repeated chunk failure",
			{ source, error },
		);
		await clearServiceWorkersAndCaches();
		return redirectToPosApp(CHUNK_CACHE_RECOVERY_PARAM);
	}

	window.sessionStorage.setItem(CHUNK_RECOVERY_TERMINAL_KEY, "1");
	window.sessionStorage.removeItem(CHUNK_RECOVERY_IN_PROGRESS_KEY);
	console.error("Chunk recovery: automatic recovery exhausted", {
		source,
		error,
	});
	return false;
}
