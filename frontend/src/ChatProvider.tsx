import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

const providers = {
  local: "Local mode",
  self_hosted: "Self-hosted",
};

type ProviderInfo = {
  provider: keyof typeof providers;
  model: null;
  configured: boolean;
};

export function ChatProvider() {
  const { data, isError } = useQuery({
    queryKey: ["chat-provider"],
    queryFn: ({ signal }) => api<ProviderInfo>("/chat/provider", { signal }),
    retry: false,
    refetchOnWindowFocus: true,
  });
  if (isError || !data || !Object.hasOwn(providers, data.provider)) return null;
  const name = providers[data.provider];
  const label =
    data.provider === "self_hosted" && !data.configured
      ? name + " · Setup needed"
      : name;
  return (
    <span className="chat-provider" title={label}>
      {label}
    </span>
  );
}
