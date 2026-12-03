# AISLER Push for KiCad
**Push your layout to AISLER with just one click for quick and affordable manufacturing for your
Electronic Project**

Want to use Powerful Prototyping or Amazing Assembly from AISLER? This plugin will provide you with a convenient one-click push to our service.

When you click the AISLER Push-Button we will export your project's

- Gerber Files in the right format, so that production will run ultra-smooth
- ODB++ file, as primary source for everything related to our Smart Tests and assembly services
- BOM-file to import all components you have already assigned in your project 
- P'n'P-file to get your project ready for assembly

Once the upload (– which will only take a couple of seconds –) is complete you can place your order within less than one minute. If you iterate on your design and click the push button again, we will make sure your project is stored as a new revision of that same project on our server.

## Installation 
### Installation through AISLER's Package Server (PCM)
We frequently update our plugin to accomodate downstream changes in KiCad. To always get the latest updates, we recommend to install the plugin through our Package Server which integrates into the KiCad Plugin and Content Manager (PCM). It is very simple to setup if you follow these steps.

#### 1. Setting Up an additional package repository in the PCM (you only have to do this once)
![Manage repositories](docs/manage_repositories.png)
Add our package server using the "Manage button", add a new package server with the following url: https://packages.aisler.net  
![Add new repository](docs/add_repository.png)
![Add new repository](docs/add_repository_input.png)
![Save repository](docs/save_repository.png)

#### 3. Select the AISLER KiCad Repository
Finally switch from the official KiCad Repository to AISLER's KiCad Repository. This will leave all other plugins etc. untouched.  
![Save repository](docs/select_repository.png)

#### 2. Install the Push for KiCad plugin
Select the "Fabrication plugins" tab in the PCM and select the Push For KiCad to install it.  
![Install the plugin](docs/repository_view.png)

### Note for flatpak installations
The KiCad flatpak does not contain the `requests` python module required by the plugin. In order to install the module, run the following commands:

```bash
flatpak run --command=sh org.kicad.KiCad
python -m ensurepip --upgrade
pip3 install requests
```

More information is given in the related [GitHub comment](https://github.com/Bouni/kicad-jlcpcb-tools/issues/94#issuecomment-1003599539).

## Usage
### How do revisions work?
On the initial push of a new layout, the plugin adds a comment to comment line 4 including a reference to the corresponding AISLER Project ID.  
![Comment Line 4 added](docs/project_id.png)
Each further push will add the current layout to the project as a new revision. If this is not desired, just remove the comment and a new project will be created.

Adding a revision requires you to be signed in to the AISLER account that owns the project. On the first push of a revision, the plugin opens a page in your browser. Click *Continue to AISLER*, sign in to AISLER if asked, and authorize the plugin. If AISLER does not show the *Authorize* button after signing in, go back to the plugin's page and click *Continue to AISLER* again. Afterwards the plugin remembers the authorization, so further pushes work without signing in again. The authorization is stored in `aisler-push-for-kicad.json` in your KiCad settings directory; delete this file to sign out.

### How to automatically assign parts?
In order to speed up the development to production process we support the automated matching of parts. Just add a property named either "Mpn", "MPN", "mpn" or "AISLER_MPN" to your schematic symbol properties and use the MPN of the part as value.  
![Attribute list for MPNs](docs/mpn_assign.png)

### How to export data locally
Due to company-wide firewall restrictions, direct upload may not work. In this case, it is possible to export all data locally as a ZIP file, which can then be uploaded manually.
To enable this option, open the "Board Setup", select "Text Variables", and add a new variable called "aisler_export_locally". The value itself does not matter. Once this is set, the plugin will place a ZIP file next to the kicad_pcb file instead of uploading it directly.
If you want to specify a custom location for the local export relative to the project directory, you can add another text variable called "aisler_local_export_path". The value of this variable specifies the target directory relative to your project location.
If it is left empty, the plugin will place the ZIP file next to the kicad_pcb file. If you enter "\Fabrication", for example, the plugin will create a folder called "Fabrication" next to the kicad_pcb file and place the ZIP file in that folder.

## About AISLER
[![AISLER Logo](https://aisler.net/logos/AISLER_Logo.svg)](https://aisler.net?mtm_campaign=github_pushforkicad)

AISLER PushForKiCad is developed and funded by AISLER B.V.

AISLER makes hardware less hard by providing simple electronics manufacturing for everyone. We are based in Europe and focus on amazingly affordable prices, super swift delivery and outstanding customer support. We are KiCad Platinum Sponsor as we donate a significant amount of our revenues made from KiCad designs back to the project.

[![KiCad Platinum Sponsor](https://github.com/user-attachments/assets/c646d8fb-916f-4905-a0bc-4574feabf176)](https://aisler.net?mtm_campaign=github_pushforkicad)
