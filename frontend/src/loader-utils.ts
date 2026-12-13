const APP_POSAPP_BASE_PATH = "/app/posapp";
const DESK_POSAPP_BASE_PATH = "/desk/posapp";
const DEFAULT_POSAPP_BASE_PATH = APP_POSAPP_BASE_PATH;

/**
 * Resolve the Vue router base from the live URL.
 *
 * Frappe v16:
 * - Desk lives under /desk ( /app/* permanently redirects to /desk/* ).
 * - default_app writes a shell into the URL, e.g.
 *   /desk/posawesome/posapp/overview. That shell must stay; stripping it
 *   fights write_shell_into_url and hard-reloads forever.
 */
export function getPosAppBasePath(
	pathname = typeof window !== "undefined"
		? window.location?.pathname || ""
		: "",
): string {
	const shelledDesk = pathname.match(
		/^(\/desk\/[^/]+\/posapp)(?=\/|$)/i,
	);
	if (shelledDesk?.[1]) {
		return shelledDesk[1];
	}
	if (/^\/desk\/posapp(?=\/|$)/i.test(pathname)) {
		return DESK_POSAPP_BASE_PATH;
	}
	const shelledApp = pathname.match(/^(\/app\/[^/]+\/posapp)(?=\/|$)/i);
	if (shelledApp?.[1]) {
		return shelledApp[1];
	}
	if (/^\/app\/posapp(?=\/|$)/i.test(pathname)) {
		return APP_POSAPP_BASE_PATH;
	}
	if (pathname === "/desk" || pathname.startsWith("/desk/")) {
		return DESK_POSAPP_BASE_PATH;
	}
	if (pathname === "/app" || pathname.startsWith("/app/")) {
		return APP_POSAPP_BASE_PATH;
	}
	return DESK_POSAPP_BASE_PATH;
}

function trimTrailingSlash(path: string): string {
	if (!path) {
		return path;
	}

	if (path.length <= 1) {
		return path;
	}

	return path.replace(/\/+$/, "") || "/";
}

function escapeRegex(value: string): string {
	return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function resolvePosAppPathMatch(pathname: string, basePath: string) {
	if (!pathname || !basePath) {
		return null;
	}

	const normalizedBasePath = trimTrailingSlash(basePath);
	const matcher = new RegExp(
		`^${escapeRegex(normalizedBasePath)}(?:(/.*))?$`,
		"i",
	);
	const match = pathname.match(matcher);
	if (!match) {
		return null;
	}

	return {
		normalizedBasePath,
		suffix: match[1] || "",
	};
}

export function resolvePosAppNormalizedPath(
	pathname: string,
	basePath = DEFAULT_POSAPP_BASE_PATH,
): string | null {
	const match = resolvePosAppPathMatch(pathname, basePath);
	if (!match) {
		return null;
	}

	const normalizedSuffix =
		match.suffix === "/" ? "" : trimTrailingSlash(match.suffix);
	const normalizedPath = normalizedSuffix
		? `${match.normalizedBasePath}${normalizedSuffix}`
		: match.normalizedBasePath;

	if (normalizedPath === pathname) {
		return null;
	}

	return normalizedPath;
}

export function resolvePosAppRouteFullPath(
	locationLike: { pathname?: string; search?: string; hash?: string } | null | undefined,
	basePath = DEFAULT_POSAPP_BASE_PATH,
): string | null {
	const pathname = locationLike?.pathname || "";
	const match = resolvePosAppPathMatch(pathname, basePath);
	if (!match) {
		return null;
	}

	const suffix = match.suffix === "/" ? "" : trimTrailingSlash(match.suffix);
	const routePath = suffix || "/";
	return `${routePath}${locationLike?.search || ""}${locationLike?.hash || ""}`;
}

export function buildPosAppRecoveryLocation(
	locationLike: { pathname?: string; search?: string; hash?: string } | null | undefined,
	param: string,
	token: string | number = Date.now(),
	basePath = DEFAULT_POSAPP_BASE_PATH,
): string {
	const normalizedPath =
		resolvePosAppNormalizedPath(locationLike?.pathname || "", basePath) ||
		locationLike?.pathname ||
		trimTrailingSlash(basePath);
	const searchParams = new URLSearchParams(locationLike?.search || "");
	searchParams.set(param, String(token));
	const query = searchParams.toString();
	return `${normalizedPath}${query ? `?${query}` : ""}${locationLike?.hash || ""}`;
}
