const POS_ALIAS_BASE_PATHS = ["/app/pos", "/desk/pos"];

function getPosCanonicalBasePath(pathname = "") {
	if (pathname === "/desk" || pathname.startsWith("/desk/")) {
		return "/desk/posapp";
	}
	if (pathname === "/app" || pathname.startsWith("/app/")) {
		return "/app/posapp";
	}
	return "/desk/posapp";
}

function buildCanonicalPosAppUrl() {
	const pathname = typeof window !== "undefined" && window.location ? window.location.pathname || "" : "";
	const search = typeof window !== "undefined" && window.location ? window.location.search || "" : "";
	const hash = typeof window !== "undefined" && window.location ? window.location.hash || "" : "";

	let suffix = "";
	for (const aliasBase of POS_ALIAS_BASE_PATHS) {
		if (pathname && pathname.toLowerCase().startsWith(`${aliasBase.toLowerCase()}/`)) {
			suffix = pathname.slice(aliasBase.length);
			break;
		}
	}

	return `${getPosCanonicalBasePath(pathname)}${suffix}${search}${hash}`;
}

function redirectToCanonicalPosApp() {
	if (typeof window === "undefined" || !window.location) {
		return;
	}

	const targetUrl = buildCanonicalPosAppUrl();
	const currentUrl = `${window.location.pathname || ""}${window.location.search || ""}${window.location.hash || ""}`;
	if (targetUrl !== currentUrl) {
		window.location.replace(targetUrl);
	}
}

frappe.pages["pos"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({
		parent: wrapper,
		title: "POS Awesome",
		single_column: true,
	});

	redirectToCanonicalPosApp();
};

frappe.pages["pos"].on_page_show = function () {
	redirectToCanonicalPosApp();
};
