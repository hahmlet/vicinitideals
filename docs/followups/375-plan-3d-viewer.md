# 375. 3D home viewer on viciniti.deals

Asked for through the Factory session on 12-23 (not yet confirmed by Steph in the FLATS session). GET /flats/plans/{design_key}/3d, near full screen, opened by a big button on the Plans page, with a way back. PUT /api/factory/plans/{design_key}/viewer publishes the scene data (key only), copying the Materials pattern; one migration (0171 free on 12-23). Viewer JS and CSS are static files in the repo; no stored HTML or script. Nothing in flats/ or app/engines/.
Next: review the branch when the Factory session sends it, confirm with Steph, merge, deploy; the Factory session then publishes the data. Drag-to-resize and "save as a Plan" come later and need Steph's go-ahead.
