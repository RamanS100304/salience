import type { Metadata } from 'next';
import { unstable_rethrow } from 'next/navigation';

import { FadeIn } from '@/components/motion/fade-in';
import { DisclaimerBanner } from '@/components/shared/disclaimer-banner';
import { ErrorState } from '@/components/shared/error-state';
import { PageHeader } from '@/components/shared/page-header';
import { getDisclaimerText } from '@/features/analysis/queries';
import { requirePermission } from '@/features/auth/queries';
import { ModelInformationView } from '@/features/model-information/components/model-information-view';
import {
  type ModelInformationPageData,
  getModelInformation,
} from '@/features/model-information/queries';

export const metadata: Metadata = { title: 'Model information' };

const TITLE = 'Model information';
const DESCRIPTION = 'How Salience rates a message, and what its models are known to get wrong.';

/**
 * Model information (M9): the running models, how a score becomes a rating,
 * what each emotion means, and the models' known limitations — for every role
 * (`model:read` is in every role's baseline, ADR-081).
 *
 * Everything said about the models is read from the API on each request, never
 * written here (ADR-080). The decision-support notice sits under the title:
 * this is the page that says what the models can and cannot do.
 */
export default async function ModelInformationPage() {
  // Hiding the navigation entry is not protection; the route asserts
  // the same capability the sidebar filters on.
  await requirePermission('model:read');

  const pendingDisclaimer = getDisclaimerText();
  let data: ModelInformationPageData;
  try {
    data = await getModelInformation();
  } catch (error) {
    unstable_rethrow(error);
    return (
      <div className="space-y-8">
        <PageHeader title={TITLE} description={DESCRIPTION} />
        <ErrorState title="Model information could not be loaded" error={error} />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <FadeIn>
        <PageHeader title={TITLE} description={DESCRIPTION} />
      </FadeIn>
      <DisclaimerBanner text={await pendingDisclaimer} />
      <FadeIn delay={0.06}>
        <ModelInformationView active={data.active} information={data.information} />
      </FadeIn>
    </div>
  );
}
