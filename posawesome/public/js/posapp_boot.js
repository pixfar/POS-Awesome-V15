(() => {
	const SPLASH_ID = "posa-boot-splash";
	const BOOTING_CLASS = "posa-booting";
	let dismissed = false;

	const isPosAppPath = (pathname = window.location.pathname || "") =>
		/\/posapp(?:\/|$)/i.test(pathname);

	const resolveLogoUrl = () => {
		try {
			const bootLogo =
				window.frappe &&
				frappe.boot &&
				(frappe.boot.pos_app_logo || frappe.boot.app_logo_url || frappe.boot.logo_url);
			if (bootLogo) {
				return bootLogo;
			}
		} catch (error) {
			// ignore
		}
		return "/assets/posawesome/icons/logo-144.png";
	};

	const ensureSplash = () => {
		if (dismissed || !isPosAppPath()) {
			return null;
		}

		document.documentElement.classList.add(BOOTING_CLASS);

		let splash = document.getElementById(SPLASH_ID);
		if (splash) {
			return splash;
		}

		const host = document.body || document.documentElement;
		splash = document.createElement("div");
		splash.id = SPLASH_ID;
		splash.setAttribute("role", "status");
		splash.setAttribute("aria-label", "Loading POS Awesome");

		const inner = document.createElement("div");
		inner.className = "posa-boot-splash-inner";

		const img = document.createElement("img");
		img.src = resolveLogoUrl();
		img.alt = "POS Awesome";
		img.onerror = () => {
			const mark = document.createElement("div");
			mark.className = "posa-boot-splash-mark";
			img.replaceWith(mark);
		};
		inner.appendChild(img);
		splash.appendChild(inner);
		host.appendChild(splash);
		return splash;
	};

	const dismissSplash = () => {
		dismissed = true;
		document.documentElement.classList.remove(BOOTING_CLASS);
		document.getElementById(SPLASH_ID)?.remove();
	};

	const syncBootCover = () => {
		if (dismissed) {
			return;
		}
		if (isPosAppPath()) {
			ensureSplash();
			return;
		}
		document.documentElement.classList.remove(BOOTING_CLASS);
		document.getElementById(SPLASH_ID)?.remove();
	};

	const patchDeskSplashRemoval = () => {
		if (!window.frappe?.Application?.prototype) {
			return false;
		}
		const proto = frappe.Application.prototype;
		if (proto.__posaBootPatched) {
			return true;
		}
		const original = proto.make_page_container;
		proto.make_page_container = function patchedMakePageContainer() {
			if (isPosAppPath()) {
				ensureSplash();
			}
			const result = original.apply(this, arguments);
			if (isPosAppPath()) {
				ensureSplash();
			}
			return result;
		};
		proto.__posaBootPatched = true;
		return true;
	};

	window.posaShowBootSplash = () => {
		dismissed = false;
		return ensureSplash();
	};
	window.posaDismissBootSplash = dismissSplash;

	syncBootCover();
	patchDeskSplashRemoval();

	if (document.readyState === "loading") {
		document.addEventListener(
			"DOMContentLoaded",
			() => {
				patchDeskSplashRemoval();
				syncBootCover();
			},
			{ once: true },
		);
	}

	window.addEventListener("popstate", syncBootCover);

	const bindFrappeHooks = () => {
		if (!window.frappe) {
			return false;
		}
		patchDeskSplashRemoval();
		try {
			if (frappe.router && typeof frappe.router.on === "function") {
				frappe.router.on("change", syncBootCover);
			}
		} catch (error) {
			// Router may not be ready yet.
		}
		if (window.jQuery) {
			$(document).on("page-change", syncBootCover);
		}
		return true;
	};

	if (!bindFrappeHooks()) {
		const timer = window.setInterval(() => {
			if (bindFrappeHooks()) {
				window.clearInterval(timer);
				syncBootCover();
			}
		}, 50);
		window.setTimeout(() => window.clearInterval(timer), 8000);
	}

	// Safety: never leave the cover stuck if boot hangs.
	window.setTimeout(() => {
		if (!dismissed && isPosAppPath() && document.querySelector(".v-application")) {
			dismissSplash();
		}
	}, 12000);
})();
