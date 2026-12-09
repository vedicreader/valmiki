# release and publish. The Makefile includes this after it sets APP, VERSION, ZIP, STABLE_ZIP, NOTES and ENTITLEMENTS
# and checks them. Copied from Sanketa's mk/release.mk.

# release and publish use the version in Info.plist, and publish uploads the zip with its standard name
ifneq (,$(filter release publish,$(MAKECMDGOALS)))
ifneq (file,$(origin VERSION))
$(error release and publish use the version in Resources/Info.plist. Do not set VERSION)
endif
endif
ifneq (,$(filter publish,$(MAKECMDGOALS)))
ifneq (file,$(origin ZIP))
$(error publish uses its own zip name. Do not set ZIP)
endif
endif

# the commands; override, so that a value from the command line cannot replace them
override CODESIGN := codesign
override NOTARIZE := scripts/notarize.sh
override STAPLE := xcrun stapler staple
# fails for an app that has no stapled notarization ticket or that Gatekeeper does not accept
override CHECK_NOTARIZED = xcrun stapler validate $(APP) && spctl --assess --type execute -vv $(APP)
override GH := gh

# zips the app to $ZIP; an old zip goes to /tmp/valmiki-trash, because rm is not allowed here
override ZIP_APP = mkdir -p "$$(dirname "$$ZIP")" /tmp/valmiki-trash && \
	{ if [ -e "$$ZIP" ]; then mv "$$ZIP" "/tmp/valmiki-trash/$$(basename "$$ZIP")-$$$$"; fi; } && \
	ditto -c -k --keepParent $(APP) "$$ZIP"

# Developer ID signature with a secure timestamp. Notarized and stapled. Without notary
# credentials release stops; make app and make zip give a local build that is not notarized.
release: bundle
	$(CODESIGN) --force --options runtime --timestamp --entitlements $(ENTITLEMENTS) --sign "$$RELEASE_ID" $(APP)
	$(CODESIGN) --verify --deep --strict --verbose=2 $(APP)
	$(ZIP_APP)
	@$(NOTARIZE) "$$ZIP"; s=$$?; \
	if [ $$s -eq 3 ]; then echo "release stops: scripts/notarize.sh found no notary credentials, so $$ZIP is not notarized. Write ~/.config/valmiki/notary.json (or Sanketa's ~/.config/sanketa/notary.json) with key_id, issuer_id and key_path, or run 'xcrun notarytool store-credentials valmiki-notary --apple-id <id> --team-id 7632NRC559' and then 'make release NOTARY_PROFILE=valmiki-notary'." >&2; fi; \
	exit $$s
	$(STAPLE) $(APP)
	$(CHECK_NOTARIZED)
	$(ZIP_APP)

# makes the GitHub release mac-v$(VERSION) on main with the notarized zip, and the same zip as Valmiki.zip for the
# download link. The tag has a mac- prefix, so it does not clash with the v tags of the Python package.
# stops before the build and the notarization when the release of this version is on GitHub already
unpublished:
	if $(GH) release view mac-v$(VERSION) >/dev/null 2>&1; then echo "mac-v$(VERSION) is published already. For a new release, change CFBundleShortVersionString in Resources/Info.plist." >&2; exit 1; fi

publish: unpublished release
	$(CHECK_NOTARIZED)
	printf '%s\n\n%s\n\n%s\n\n%s\n' "Valmiki $(VERSION) for macOS 26 on Apple Silicon. The app has a Developer ID signature, and Apple notarized it." \
		"To install it, unzip the file and move Valmiki.app to Applications. Or run: brew install --cask vedicreader/tap/valmiki" \
		"Valmiki-$(VERSION).zip and Valmiki.zip are the same file. Valmiki.zip has a name that does not change, so the download link always gets the latest release." \
		"The app needs uv (brew install uv; the cask installs it). On the first launch, uv downloads Python and the valmiki packages one time. Valmiki needs a model provider: a Claude Code, Codex or Copilot sign-in, an API key, or a local model." > $(NOTES)
	mkdir -p /tmp/valmiki-trash
	if [ -e $(STABLE_ZIP) ]; then mv $(STABLE_ZIP) /tmp/valmiki-trash/Valmiki.zip-$$$$; fi
	cp "$$ZIP" $(STABLE_ZIP)
	$(GH) release create mac-v$(VERSION) "$$ZIP" $(STABLE_ZIP) --target "$$(git rev-parse HEAD)" --title "Valmiki $(VERSION) for Mac" --notes-file $(NOTES)
