import React from "react";
import {Composition} from "remotion";
import {VERTICAL} from "./brand";
import {calcEdit, Edit, Plan} from "./edit/Edit";
import {NameSignature, NAME_SIGNATURE_FRAMES} from "./signature/NameSignature";

export const Root: React.FC = () => (
  <>
    {/* Generic: renders any plan built by `python -m indexer.plan <slug>` (pass --props=plan.json) */}
    <Composition id="Edit" component={Edit} calculateMetadata={calcEdit} durationInFrames={30} {...VERTICAL}
      defaultProps={{} as Plan} />
    {/* End-card sign-off with the creator's name: pass --props=<file.json> holding {"name": "...", "cta": "..."} */}
    <Composition id="Name-Signature" component={NameSignature} durationInFrames={NAME_SIGNATURE_FRAMES} {...VERTICAL}
      defaultProps={{name: "Your Name", cta: "Follow for more"}} />
  </>
);
