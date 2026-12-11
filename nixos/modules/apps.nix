{ config, lib, pkgs, ... }:
# Optional apps from apps-catalogue.nix. nova.apps lists the ids to install; by default it is what
# Nova OS Setup saved in apps.json (the installed copy lives at /etc/nova-os/apps.json).
let
  catalogue = import ../apps-catalogue.nix { inherit pkgs lib; };
  picked = app: (app.core or false) || builtins.elem app.id config.nova.apps;
in
{
  options.nova.apps = lib.mkOption {
    type = lib.types.listOf lib.types.str;
    default = builtins.fromJSON (builtins.readFile ../apps.json);
    description = "Ids from apps-catalogue.nix to install.";
  };

  # mkIf per app: which apps are on is read lazily, after nova.apps itself is known.
  config = lib.mkMerge (
    [ {
      nixpkgs.config.allowUnfreePredicate = pkg:
        builtins.elem (lib.getName pkg) (lib.concatMap (a: a.unfree) (builtins.filter picked catalogue));
    } ]
    ++ map (app: lib.mkIf (picked app) app.config) catalogue
  );
}
